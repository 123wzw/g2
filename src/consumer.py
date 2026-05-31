import hashlib
import asyncio
from typing import List, Dict, Any
from datetime import datetime
from .redis_client import redis_client
from .duckdb_client import duckdb_client
from .factor_engine import factor_engine
from config import config


def get_shard_for_symbol(symbol: str, num_shards: int) -> int:
    hash_val = int(hashlib.md5(symbol.encode()).hexdigest(), 16)
    return hash_val % num_shards


class TickConsumer:
    def __init__(self, shard_id: int, num_shards: int = None):
        self.shard_id = shard_id
        self.num_shards = num_shards or config["consumer"]["num_shards"]
        self.batch_size = config["consumer"]["batch_size"]
        self.poll_timeout = config["consumer"]["poll_timeout"]
        self.consumer_name = f"consumer_shard_{shard_id}"
        self.running = False

    def should_process_symbol(self, symbol: str) -> bool:
        return get_shard_for_symbol(symbol, self.num_shards) == self.shard_id

    def process_tick(self, tick_data: Dict[str, Any]) -> Dict[str, Any]:
        symbol = tick_data["symbol"]
        price = float(tick_data["price"])
        volume = int(tick_data["volume"])
        timestamp = tick_data.get("timestamp", datetime.now().isoformat())

        recent_ticks = duckdb_client.get_recent_ticks(symbol, limit=100)

        current_tick = {
            "symbol": symbol,
            "price": price,
            "volume": volume,
            "timestamp": timestamp
        }

        factors = factor_engine.calculate_factors(symbol, current_tick, recent_ticks)

        return {
            "symbol": symbol,
            "timestamp": timestamp,
            "price": price,
            "volume": volume,
            "factors": factors
        }

    def run(self) -> None:
        print(f"Starting consumer {self.consumer_name}...")
        redis_client.create_consumer_group()
        self.running = True

        while self.running:
            try:
                streams = redis_client.read_stream(
                    self.consumer_name,
                    count=self.batch_size,
                    block=self.poll_timeout
                )

                if not streams:
                    continue

                processed_data = []
                message_ids = []

                for stream_name, messages in streams:
                    for msg_id, msg_data in messages:
                        symbol = msg_data.get("symbol", "")
                        
                        if not self.should_process_symbol(symbol):
                            redis_client.ack_message(msg_id)
                            continue

                        try:
                            result = self.process_tick(msg_data)
                            processed_data.append(result)
                            message_ids.append(msg_id)
                        except Exception as e:
                            print(f"Error processing tick {msg_id}: {e}")
                            redis_client.ack_message(msg_id)

                if processed_data:
                    duckdb_client.insert_factor_data(processed_data)
                    for msg_id in message_ids:
                        redis_client.ack_message(msg_id)
                    
                    print(f"Consumer {self.shard_id}: Processed {len(processed_data)} ticks")

            except Exception as e:
                print(f"Consumer error: {e}")
                asyncio.sleep(1)

    def stop(self) -> None:
        self.running = False


class MultiConsumer:
    def __init__(self, num_shards: int = None):
        self.num_shards = num_shards or config["consumer"]["num_shards"]
        self.consumers: List[TickConsumer] = []

    def start(self) -> None:
        import threading
        threads = []

        for i in range(self.num_shards):
            consumer = TickConsumer(shard_id=i, num_shards=self.num_shards)
            self.consumers.append(consumer)
            
            thread = threading.Thread(target=consumer.run, daemon=True)
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

    def stop(self) -> None:
        for consumer in self.consumers:
            consumer.stop()
