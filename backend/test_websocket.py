import asyncio
import websockets

async def test_connection():
    url = "ws://127.0.0.1:8000/ws?matchId=1&since=2"

    print("Connecting to Krikbuzz Live WebSocket...")

    try:
        async with websockets.connect(url) as websocket:
            print("SUCCESS: WebSocket connected!")

            try:
                while True:
                    message = await asyncio.wait_for(
                        websocket.recv(),
                        timeout=5
                    )
                    print("Received:", message)

            except asyncio.TimeoutError:
                print("Connection successful!")
                print("No new updates received in 5 seconds.")

    except Exception as error:
        print("WebSocket connection failed!")
        print("Error:", error)

asyncio.run(test_connection())
