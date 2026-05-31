import redis
from typing import Optional
from config import config


class RedisClient:
    def __init__(self):
        self.host = config["redis"]["host"]
        self.port = config["redis"]["port"]
        self.db = config["redis"]["db"]
        self.stream_name = config["redis"]["stream_name"]
        self.consumer_group = config["redis"]["consumer_group"]
        self.max_stream_length = config["redis"]["max_stream_length"]
        self._client: Optional[redis.Redis] = None

    @property
    def client(self) -> redis.Redis:
        if self._client is None:
            self._client = redis.Redis(
                host=self.host,
                port=self.port,
                db=self.db,
                decode_responses=True
            )
        return self._client

    def create_consumer_group(self) -> None:
        try:
            self.client.xgroup_create(
                self.stream_name,
                self.consumer_group,
                id="0",
                mkstream=True
            )
        except redis.exceptions.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

    def add_tick(self, tick: dict) -> str:
        return self.client.xadd(
            self.stream_name,
            tick,
            maxlen=self.max_stream_length,
            approximate=True
        )

    def read_stream(self, consumer_name: str, count: int = 100, block: int = 1000):
        return self.client.xreadgroup(
            self.consumer_group,
            consumer_name,
            {self.stream_name: ">"},
            count=count,
            block=block
        )

    def ack_message(self, message_id: str) -> None:
        self.client.xack(self.stream_name, self.consumer_group, message_id)

    def close(self) -> None:
        if self._client:
            self._client.close()


redis_client = RedisClient()
