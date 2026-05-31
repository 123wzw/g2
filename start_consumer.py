import sys
from src.consumer import MultiConsumer


def main():
    num_shards = None
    if len(sys.argv) > 1:
        num_shards = int(sys.argv[1])
    
    print(f"Starting consumer with {num_shards or 'default'} shards...")
    consumer = MultiConsumer(num_shards=num_shards)
    consumer.start()


if __name__ == "__main__":
    main()
