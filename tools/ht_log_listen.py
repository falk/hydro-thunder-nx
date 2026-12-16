import socket, sys
out = sys.argv[1]
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("0.0.0.0", 9999)); srv.listen(4)
with open(out, "ab", buffering=0) as f:
    while True:
        c, a = srv.accept()
        f.write(f"=== connection from {a} ===\n".encode())
        while (d := c.recv(65536)):
            f.write(d)
        f.write(b"=== closed ===\n")
