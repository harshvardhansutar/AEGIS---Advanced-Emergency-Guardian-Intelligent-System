import redis


client = redis.Redis(
    host="localhost",
    port=6379,
    decode_responses=True
)

print("Testing Redis connection...")

client.set(
    "aegis_test",
    "AEGIS Redis is working"
)

value = client.get(
    "aegis_test"
)

print("Redis response:", value)