"""
Simple MQTT Broker for Flood Detection System
══════════════════════════════════════════════
Run this on your laptop to receive MQTT messages from the board.
No installation required — uses only Python standard library.

Usage: python mqtt_broker.py
"""

import socket
import struct
import threading
import time
import json
import sys
import asyncio
import websockets

HOST = "0.0.0.0"
PORT = 1883
WS_PORT = 9001

# Global set of connected WebSocket clients
ws_clients = set()

async def ws_handler(websocket):
    """Handle incoming WebSocket connections from the frontend."""
    ws_clients.add(websocket)
    client_ip = websocket.remote_address[0]
    print(f"[WEBSOCKET] Frontend connected from {client_ip}")
    try:
        # Keep connection open until closed by client
        await websocket.wait_closed()
    finally:
        ws_clients.remove(websocket)
        print(f"[WEBSOCKET] Frontend disconnected ({client_ip})")

def broadcast_to_frontend(topic, payload_str):
    """Send the MQTT message to all connected WebSocket clients."""
    if not ws_clients:
        return
        
    msg = json.dumps({
        "topic": topic,
        "payload": payload_str
    })
    
    # Broadcast using asyncio thread-safe call
    try:
        loop = asyncio.get_event_loop()
        for ws in list(ws_clients):
            asyncio.run_coroutine_threadsafe(ws.send(msg), loop)
    except Exception as e:
        print(f"[WEBSOCKET] Broadcast error: {e}")

def start_ws_server():
    """Run the WebSocket server in a separate asyncio event loop."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    start_server = websockets.serve(ws_handler, HOST, WS_PORT)
    loop.run_until_complete(start_server)
    loop.run_forever()



def decode_remaining_length(sock):
    """Decode MQTT variable-length encoding."""
    multiplier = 1
    value = 0
    while True:
        byte = sock.recv(1)
        if not byte:
            return -1
        b = byte[0]
        value += (b & 0x7F) * multiplier
        if (b & 0x80) == 0:
            break
        multiplier *= 128
    return value


def encode_remaining_length(length):
    """Encode MQTT variable-length encoding."""
    result = b""
    while True:
        byte = length % 128
        length = length // 128
        if length > 0:
            byte |= 0x80
        result += bytes([byte])
        if length == 0:
            break
    return result


def read_utf8_string(data, offset):
    """Read a UTF-8 encoded string from MQTT packet."""
    if offset + 2 > len(data):
        return "", offset
    str_len = struct.unpack("!H", data[offset : offset + 2])[0]
    offset += 2
    s = data[offset : offset + str_len].decode("utf-8", errors="replace")
    offset += str_len
    return s, offset


def handle_client(conn, addr, clients, lock):
    """Handle a single MQTT client connection."""
    client_id = "unknown"
    try:
        while True:
            # Read fixed header
            header = conn.recv(1)
            if not header:
                break

            packet_type = (header[0] & 0xF0) >> 4
            remaining = decode_remaining_length(conn)
            if remaining < 0:
                break

            payload = b""
            if remaining > 0:
                payload = b""
                while len(payload) < remaining:
                    chunk = conn.recv(remaining - len(payload))
                    if not chunk:
                        break
                    payload += chunk

            # CONNECT (1)
            if packet_type == 1:
                # Parse client ID from CONNECT
                offset = 0
                # Skip protocol name
                proto_name, offset = read_utf8_string(payload, offset)
                # Protocol level
                offset += 1
                # Connect flags
                offset += 1
                # Keep alive
                offset += 2
                # Client ID
                client_id, offset = read_utf8_string(payload, offset)

                print(
                    f"\n[BROKER] Client connected: {client_id} from {addr[0]}:{addr[1]}"
                )

                # Send CONNACK (success)
                connack = b"\x20\x02\x00\x00"
                conn.sendall(connack)

                with lock:
                    clients.append(conn)

            # PUBLISH (3)
            elif packet_type == 3:
                offset = 0
                topic, offset = read_utf8_string(payload, offset)
                message = payload[offset:].decode("utf-8", errors="replace")

                # Pretty print the JSON payload
                timestamp = time.strftime("%H:%M:%S")
                print(f"\n[{timestamp}] Topic: {topic}")
                try:
                    data = json.loads(message)
                    print("┌─────────────────────────────────────────┐")
                    for key, val in data.items():
                        print(f"│  {key:.<25s} {str(val):.>14s} │")
                    print("└─────────────────────────────────────────┘")
                    # Broadcast to any connected frontend websites
                    broadcast_to_frontend(topic, message)
                except (json.JSONDecodeError, ValueError):
                    print(f"  Payload: {message}")
                    broadcast_to_frontend(topic, message)

            # PINGREQ (12)
            elif packet_type == 12:
                # Send PINGRESP
                conn.sendall(b"\xd0\x00")

            # DISCONNECT (14)
            elif packet_type == 14:
                print(f"[BROKER] Client {client_id} disconnected gracefully.")
                break

    except (ConnectionResetError, BrokenPipeError, OSError):
        print(f"[BROKER] Client {client_id} connection lost.")
    finally:
        with lock:
            if conn in clients:
                clients.remove(conn)
        try:
            conn.close()
        except Exception:
            pass


def main():
    clients = []
    lock = threading.Lock()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(5)

    print("=" * 50)
    print("  FLOOD DETECTION — MQTT & WEBSOCKET BROKER")
    print("=" * 50)
    print(f"  [MQTT] Listening on {HOST}:{PORT} (Board)")
    print(f"  [ WS ] Listening on {HOST}:{WS_PORT} (Website)")
    print(f"  Waiting for board to connect...")
    print(f"  Press Ctrl+C to stop")
    print("=" * 50)

    # Start WebSocket server in background thread
    ws_thread = threading.Thread(target=start_ws_server, daemon=True)
    ws_thread.start()

    try:
        while True:
            conn, addr = server.accept()
            t = threading.Thread(
                target=handle_client, args=(conn, addr, clients, lock), daemon=True
            )
            t.start()
    except KeyboardInterrupt:
        print("\n[BROKER] Shutting down...")
    finally:
        server.close()


if __name__ == "__main__":
    main()
