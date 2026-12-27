"""The refused pages in a bucket (fleet/bucket.py): on moto here, on SeaweedFS with TEST_S3_ENDPOINT."""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import socket

import pytest

from fleet import bucket, cases, cli, kept, metrics, state
from fleet.config import Config
from fleet.fetcher import Response
from fleet.queue import Queue, run_key
from fleet.tasks import Task

from . import test_end_to_end as site
from .conftest import target_site
from .test_kept import kept_bytes, refuse  # noqa: F401 (fixture)

REAL = bool(os.environ.get("TEST_S3_ENDPOINT"))


def config(name: str, **changes) -> Config:
    return Config(**{**site.FAST.__dict__, "s3_bucket": name, **changes})


def keys(name: str) -> list[str]:
    return [o["Key"] for o in bucket.client().list_objects_v2(Bucket=name).get("Contents", [])]


@pytest.fixture
def down(monkeypatch):
    """Sends the client to an address where nothing answers, until `undo`."""
    patch = pytest.MonkeyPatch()

    def start() -> pytest.MonkeyPatch:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        patch.setenv("AWS_ENDPOINT_URL_S3", f"http://127.0.0.1:{port}")
        bucket.client.cache_clear()
        return patch

    yield start
    patch.undo()
    bucket.client.cache_clear()


async def refused_run(redis, refuse, name: str, *endings: str, **changes) -> dict:  # noqa: F811
    patch = refuse(*endings)
    with target_site(20) as (base, _):
        v = await site.collect(redis, base, config=config(name, **changes))
    patch.undo()
    assert v["status"] == "incomplete" and v["dead_with_page"] == len(endings), v
    return v


async def test_a_refused_page_goes_to_the_bucket_and_is_read_from_there(redis, refuse, s3):  # noqa: F811
    v = await refused_run(redis, refuse, s3, "/notices/7", "/notices/8")
    addresses = await redis.hvals(run_key(v["run"], "pages"))
    assert sorted(addresses) == sorted(f"s3://{s3}/{k}" for k in keys(s3)) and len(addresses) == 2
    assert all(k.startswith(f"refused/{v['run']}/") for k in keys(s3))
    body = bucket.client().get_object(Bucket=s3, Key=keys(s3)[0])["Body"].read()
    assert kept.unpack(gzip.decompress(body).decode()).status == 200

    queue = Queue(redis)
    result = await kept.reread(redis, queue, v["run"])
    assert (result.read, result.without_page) == (2, 0)
    assert (await state.verdict(redis, queue, v["run"]))["status"] == "ok"
    assert await state.items(redis, v["run"]) == site.expected(20)
    assert await redis.hlen(run_key(v["run"], "pages")) == 0 == await kept_bytes(redis, v["run"])
    assert len(keys(s3)) == 2  # the rule of the bucket is what deletes them


async def test_the_limit_is_only_for_what_stays_in_redis(redis, s3):
    queue = Queue(redis)
    task, other = (Task(run="r1", kind="detail", url=f"https://example.test/{i}") for i in (1, 2))
    await redis.hset(run_key("r1", "meta"), "kept_bytes", 1024 * 1024)  # full
    page = Response("https://example.test/1", 200, "x", b"x", {"set-cookie": "id=secret"})
    assert not await kept.keep(queue, other, page, 1)
    assert await kept.keep(queue, task, page, 1, s3)
    assert kept.unpack(await kept.fetch(queue, "r1", task.key())).headers == {}  # nor the cookies there
    newer = Response("https://example.test/1", 200, "y", b"y")
    assert await kept.keep(queue, task, newer, 1, s3) and len(keys(s3)) == 1  # in the place of the first
    assert kept.unpack(await kept.fetch(queue, "r1", task.key())) == newer


@pytest.mark.parametrize(
    "failure",
    [
        "down",
        "no credential",
        pytest.param("no bucket", marks=pytest.mark.skipif(REAL, reason="SeaweedFS creates it; S3 refuses")),
        pytest.param("wrong key", marks=pytest.mark.skipif(not REAL, reason="moto takes any key")),
    ],
)
async def test_a_page_the_bucket_does_not_take_stays_in_redis(
    redis,
    refuse,  # noqa: F811
    s3,
    down,
    failure,
    monkeypatch,
    caplog,
    tmp_path,
):
    before = metrics.BUCKET_ERRORS._value.get()
    if failure == "down":
        down()
    if failure == "no credential":  # the file it comes from is not there: not an error of boto3's own
        monkeypatch.delenv("AWS_ACCESS_KEY_ID")
        monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")
        monkeypatch.setenv("AWS_ROLE_ARN", "arn:aws:iam::123456789012:role/fleet")
        monkeypatch.setenv("AWS_WEB_IDENTITY_TOKEN_FILE", str(tmp_path / "missing"))
        bucket.client.cache_clear()
    if failure == "wrong key":
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "another")
        bucket.client.cache_clear()
    v = await refused_run(redis, refuse, f"{s3}-missing" if failure == "no bucket" else s3, "/notices/7")
    assert metrics.BUCKET_ERRORS._value.get() == before + 1
    assert "page not in the bucket, keeping it in Redis" in caplog.text
    assert await kept_bytes(redis, v["run"]) > 100
    assert (await kept.reread(redis, Queue(redis), v["run"])).read == 1  # without the bucket


async def test_a_bucket_down_is_not_a_page_missing(redis, refuse, s3, down, tmp_path):  # noqa: F811
    v = await refused_run(redis, refuse, s3, "/notices/7")
    queue = Queue(redis)
    dead = await queue.dead(v["run"])
    patch = down()
    with pytest.raises(bucket.BucketError):
        await kept.reread(redis, queue, v["run"])
    with pytest.raises(bucket.BucketError):
        await cases.save(queue, v["run"], tmp_path)
    assert await queue.dead(v["run"]) == dead and (await state.verdict(redis, queue, v["run"]))["dead_with_page"] == 1
    patch.undo()
    bucket.client.cache_clear()
    assert len((await cases.save(queue, v["run"], tmp_path)).new) == 1
    assert (await kept.reread(redis, queue, v["run"])).read == 1


async def test_a_page_whose_days_are_over_is_for_the_site(redis, refuse, s3, caplog):  # noqa: F811
    v = await refused_run(redis, refuse, s3, "/notices/7")
    bucket.client().delete_object(Bucket=s3, Key=keys(s3)[0])
    result = await kept.reread(redis, Queue(redis), v["run"])
    assert (result.read, result.without_page) == (0, 1) and "no longer in the bucket" in caplog.text
    assert (await state.verdict(redis, Queue(redis), v["run"]))["status"] == "incomplete"


@pytest.fixture
def denied(monkeypatch):
    """The bucket answers with this error, instead of the page."""
    from botocore.exceptions import ClientError

    def start(code: str) -> None:
        def get_object(**_):
            raise ClientError({"Error": {"Code": code, "Message": "no"}}, "GetObject")

        monkeypatch.setattr(bucket.client(), "get_object", get_object)

    return start


@pytest.mark.parametrize("body", [b"cut", *(gzip.compress(t, mtime=0) for t in (b"", b"{}", b"<html>other"))], ids=repr)
async def test_a_page_that_cannot_be_read_does_not_stop_the_others(redis, refuse, s3, tmp_path, body):  # noqa: F811
    v = await refused_run(redis, refuse, s3, "/notices/7", "/notices/8", "/notices/9")
    queue = Queue(redis)
    first = (await queue.kept_page(v["run"], next(iter(await queue.dead(v["run"]))))).split("/", 3)[3]
    bucket.client().put_object(Bucket=s3, Key=first, Body=body)
    saved = await cases.save(queue, v["run"], tmp_path)
    assert (len(saved.new), saved.unreadable, saved.without_page) == (2, 1, 0)
    result = await kept.reread(redis, queue, v["run"])
    assert (result.read, result.unreadable, result.without_page) == (2, 1, 0)
    after = await state.verdict(redis, queue, v["run"])
    assert after["status"] == "incomplete" and after["dead_with_page"] == 1  # still there to be read


@pytest.mark.parametrize("code", ["AccessDenied", "InvalidObjectState", "KMS.DisabledException"])
async def test_a_page_the_bucket_refuses_is_not_a_page_that_is_gone(redis, refuse, s3, denied, code, caplog):  # noqa: F811
    v = await refused_run(redis, refuse, s3, "/notices/7", "/notices/8")
    denied(code)
    result = await kept.reread(redis, Queue(redis), v["run"])
    assert (result.read, result.unreadable, result.without_page) == (0, 2, 0)
    assert ("s3:ListBucket" in caplog.text) == (code == "AccessDenied")


@pytest.mark.parametrize("code", ["NoSuchBucket", "ExpiredToken", "SlowDown", "InternalError"])
def test_an_error_of_the_whole_bucket_is_not_of_the_page(s3, denied, code):
    denied(code)
    with pytest.raises(bucket.BucketError) as e:
        bucket.get(f"s3://{s3}/refused/a")
    assert not isinstance(e.value, bucket.PageError)


def test_a_connection_that_ends_in_the_middle_is_not_a_damaged_page(s3, monkeypatch):
    from botocore.exceptions import IncompleteReadError

    class Body:
        def read(self):
            raise IncompleteReadError(actual_bytes=1, expected_bytes=2)

    monkeypatch.setattr(bucket.client(), "get_object", lambda **_: {"Body": Body()})
    with pytest.raises(bucket.BucketError) as e:
        bucket.get(f"s3://{s3}/refused/a")
    assert not isinstance(e.value, bucket.PageError)


def test_the_region_is_the_one_of_either_variable(s3, monkeypatch):
    monkeypatch.delenv("AWS_DEFAULT_REGION")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    bucket.client.cache_clear()
    assert bucket.client().meta.region_name == "us-west-2"
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")  # the one boto3 reads comes first
    bucket.client.cache_clear()
    assert bucket.client().meta.region_name == "eu-west-1"


def test_only_a_missing_object_is_none(s3):
    address = bucket.put(s3, "refused/a", "ção \U0001f384" * 500)
    assert bucket.get(address) == "ção \U0001f384" * 500
    assert bucket.get(f"s3://{s3}/refused/b") is None
    with pytest.raises(bucket.BucketError):
        bucket.get(f"s3://{s3}-missing/refused/a")
    whole = bucket.client().get_object(Bucket=s3, Key="refused/a")["Body"].read()
    for body in (whole[:-9], whole[:20], b"", b"<html>", whole[:30] + b"\0" + whole[31:]):
        bucket.client().put_object(Bucket=s3, Key="refused/a", Body=body)
        with pytest.raises(bucket.BucketError):
            bucket.get(address)


def rules(name: str) -> dict[str, dict]:
    return {r["ID"]: r for r in bucket.client().get_bucket_lifecycle_configuration(Bucket=name)["Rules"] if r.get("ID")}


def test_the_setup_can_repeat_and_leaves_the_rules_of_others(s3):
    other = {"ID": "theirs", "Status": "Enabled", "Filter": {"Prefix": "other/"}, "Expiration": {"Days": 90}}
    mine = rules(s3)[bucket.RULE]
    bucket.client().put_bucket_lifecycle_configuration(Bucket=s3, LifecycleConfiguration={"Rules": [mine, other]})
    assert not bucket.setup(s3, 7)
    found = rules(s3)
    assert {name: rule["Expiration"]["Days"] for name, rule in found.items()} == {bucket.RULE: 7, "theirs": 90}
    assert found[bucket.RULE]["Filter"]["Prefix"] == bucket.PREFIX


def test_the_commands(monkeypatch, capsys, refuse, s3, down, tmp_path):  # noqa: F811
    import fakeredis

    server = fakeredis.FakeServer()

    def connect(_config=None):
        return fakeredis.FakeAsyncRedis(server=server, decode_responses=True)

    monkeypatch.setattr(cli, "_redis", connect)
    with pytest.raises(SystemExit):
        cli.main(["bucket"])
    monkeypatch.setenv("FLEET_S3_BUCKET", f"{s3}-new")
    assert cli.main(["bucket"]) == 0 and "created in us-east-1, each page goes after 30 days" in capsys.readouterr().out
    assert cli.main(["bucket", "--days", "5"]) == 0 and "already there" in capsys.readouterr().out
    assert rules(f"{s3}-new")[bucket.RULE]["Expiration"]["Days"] == 5

    v = asyncio.run(refused_run(connect(), refuse, s3, "/notices/7"))
    patch = down()
    assert cli.main(["bucket"]) == 1
    assert cli.main(["cases", "save", v["run"], "--folder", str(tmp_path)]) == 1
    assert cli.main(["reread", v["run"]]) == 1 and "the bucket failed" in capsys.readouterr().err
    patch.undo()
    bucket.client.cache_clear()
    whole = bucket.client().get_object(Bucket=s3, Key=keys(s3)[0])["Body"].read()
    bucket.client().put_object(Bucket=s3, Key=keys(s3)[0], Body=whole[:20])
    for command in (["cases", "save", v["run"], "--folder", str(tmp_path)], ["reread", v["run"]]):
        assert cli.main(command) == 1 and "1 pages could not be read from the bucket" in capsys.readouterr().out
    bucket.client().put_object(Bucket=s3, Key=keys(s3)[0], Body=whole)
    assert cli.main(["reread", v["run"]]) == 0  # the page is read from its address, wherever new ones go
    capsys.readouterr()
    assert cli.main(["verify", v["run"]]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"
