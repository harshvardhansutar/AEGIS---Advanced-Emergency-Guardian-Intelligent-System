import asyncio
import websockets


async def test_websocket():

    uri = "ws://127.0.0.1:8000/ws/alerts"

    print("Connecting to AEGIS WebSocket...")

    async with websockets.connect(uri) as websocket:

        print("Connected successfully!")

        while True:

            message = await websocket.recv()

            print(
                "EVENT RECEIVED:",
                message
            )


asyncio.run(
    test_websocket()
)