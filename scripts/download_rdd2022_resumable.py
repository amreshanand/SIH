#!/usr/bin/env python3
"""Bulletproof resumable chunked downloader for RDD2022 from Figshare/Cloudflare R2.

Avoids curl's `302 -> 200 OK` restart trap on Cloudflare connection resets by:
- Downloading 64 MiB byte-range chunks with fresh redirects per chunk.
- Strictly verifying HTTP 206 Partial Content + Content-Range + exact chunk length.
- Writing directly to exact file offsets (preserving any valid prefix downloaded so far).
- Persisting completed chunk indices in a JSON state file for safe crash/resume.
- Verifying final byte size and MD5 checksum against Figshare metadata.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

FIGSHARE_URL = "https://ndownloader.figshare.com/files/38030910"
EXPECTED_SIZE = 13264172619
EXPECTED_MD5 = "b62bd51d2ffcfaa76c60f234f0cc2bb3"
CHUNK_SIZE = 64 * 1024 * 1024  # 64 MiB


def fetch_chunk(idx: int, start: int, end: int, out_path: Path, lock: threading.Lock, tmp_dir: Path) -> int:
    expected_len = end - start + 1
    part_path = tmp_dir / f"chunk_{idx:04d}.part"
    hdr_path = tmp_dir / f"chunk_{idx:04d}.hdr"

    for attempt in range(1, 13):
        try:
            if part_path.exists():
                part_path.unlink()
            if hdr_path.exists():
                hdr_path.unlink()

            cmd = [
                "curl", "-sS", "-L", "--fail",
                "--connect-timeout", "30",
                "--max-time", "300",
                "-H", f"Range: bytes={start}-{end}",
                "-D", str(hdr_path),
                "-o", str(part_path),
                FIGSHARE_URL,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"curl exit {res.returncode}: {res.stderr.strip()}")

            headers = hdr_path.read_text(encoding="utf-8", errors="replace")
            if "206" not in headers:
                raise RuntimeError(f"Server did not return 206 Partial Content (attempt {attempt})")
            expected_cr = f"bytes {start}-{end}/{EXPECTED_SIZE}".lower()
            if expected_cr not in headers.lower():
                raise RuntimeError(f"Content-Range mismatch; expected '{expected_cr}'")

            actual_len = part_path.stat().st_size
            if actual_len != expected_len:
                raise RuntimeError(f"Chunk length mismatch: got {actual_len}, expected {expected_len}")

            data = part_path.read_bytes()
            with lock:
                with out_path.open("r+b") as fh:
                    fh.seek(start)
                    fh.write(data)
            part_path.unlink(missing_ok=True)
            hdr_path.unlink(missing_ok=True)
            return idx
        except Exception as exc:  # noqa: BLE001
            print(f"[Retry {attempt}/12] chunk {idx} ({start}-{end}): {exc}", flush=True)
            time.sleep(min(30, 2 * attempt))

    raise RuntimeError(f"Failed to download chunk {idx} ({start}-{end}) after 12 attempts")


def main() -> int:
    raw_dir = Path(__file__).resolve().parents[1] / "data" / "rdd2022_raw"
    out_path = raw_dir / "RDD2022_released_through_CRDDC2022.zip"
    state_path = raw_dir / "download_chunks_state.json"
    tmp_dir = raw_dir / "tmp_chunks"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    # Check existing valid prefix (must start with ZIP magic PK\x03\x04)
    preserved_prefix = 0
    if out_path.exists():
        sz = out_path.stat().st_size
        with out_path.open("rb") as fh:
            magic = fh.read(4)
        if magic == b"PK\x03\x04" and sz <= EXPECTED_SIZE:
            preserved_prefix = sz
            print(f"[Init] Preserving verified ZIP prefix: {preserved_prefix:,} bytes ({preserved_prefix/1e9:.3f} GB)", flush=True)
        else:
            print(f"[Init] Existing file magic={magic!r} size={sz}; starting fresh.", flush=True)
            out_path.unlink()

    if not out_path.exists():
        with out_path.open("wb") as fh:
            fh.truncate(EXPECTED_SIZE)
    elif out_path.stat().st_size < EXPECTED_SIZE:
        with out_path.open("r+b") as fh:
            fh.truncate(EXPECTED_SIZE)

    # Build chunk table
    chunks: list[tuple[int, int, int]] = []
    pos = 0
    idx = 0
    while pos < EXPECTED_SIZE:
        end = min(EXPECTED_SIZE - 1, pos + CHUNK_SIZE - 1)
        chunks.append((idx, pos, end))
        pos = end + 1
        idx += 1

    # Load state or initialize from preserved prefix
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        done = set(state.get("done_chunks", []))
        print(f"[Resume] Loaded state: {len(done)}/{len(chunks)} chunks complete.", flush=True)
    else:
        done = {i for (i, s, e) in chunks if e < preserved_prefix}
        state_path.write_text(
            json.dumps({
                "expected_size": EXPECTED_SIZE,
                "expected_md5": EXPECTED_MD5,
                "chunk_size": CHUNK_SIZE,
                "total_chunks": len(chunks),
                "preserved_prefix_bytes": preserved_prefix,
                "done_chunks": sorted(done),
            }, indent=2),
            encoding="utf-8",
        )
        print(f"[Init] Marked {len(done)}/{len(chunks)} full prefix chunks complete.", flush=True)

    # Handle partial chunk boundary if preserved_prefix falls inside a chunk
    pending: list[tuple[int, int, int]] = []
    for i, s, e in chunks:
        if i in done:
            continue
        if s < preserved_prefix <= e:
            pending.append((i, preserved_prefix, e))
        else:
            pending.append((i, s, e))

    print(f"[Download] {len(pending)} chunks remaining ({sum(e - s + 1 for _, s, e in pending)/1e9:.3f} GB). Workers=3", flush=True)

    lock = threading.Lock()
    t0 = time.time()
    completed_bytes = sum(
        (e - s + 1) for (i, s, e) in chunks if i in done
    ) + sum(
        (preserved_prefix - s) for (i, s, e) in chunks if i not in done and s < preserved_prefix <= e
    )
    session_bytes = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        fut_map = {
            ex.submit(fetch_chunk, i, s, e, out_path, lock, tmp_dir): (i, s, e)
            for (i, s, e) in pending
        }
        for fut in concurrent.futures.as_completed(fut_map):
            i, s, e = fut_map[fut]
            fut.result()
            clen = e - s + 1
            with lock:
                done.add(i)
                completed_bytes += clen
                session_bytes += clen
                state_path.write_text(
                    json.dumps({
                        "expected_size": EXPECTED_SIZE,
                        "expected_md5": EXPECTED_MD5,
                        "chunk_size": CHUNK_SIZE,
                        "total_chunks": len(chunks),
                        "preserved_prefix_bytes": preserved_prefix,
                        "done_chunks": sorted(done),
                    }, indent=2),
                    encoding="utf-8",
                )
            elapsed = max(0.1, time.time() - t0)
            rate = session_bytes / elapsed
            eta_min = (EXPECTED_SIZE - completed_bytes) / max(1.0, rate) / 60.0
            print(
                f"[Chunk {len(done)}/{len(chunks)}] +{clen/1e6:.1f} MB | "
                f"{completed_bytes/1e9:.3f}/{EXPECTED_SIZE/1e9:.3f} GB ({completed_bytes/EXPECTED_SIZE*100:.1f}%) | "
                f"avg {rate/1e6:.2f} MB/s | ETA {eta_min:.1f} min",
                flush=True,
            )

    # Clean up temp dir
    try:
        tmp_dir.rmdir()
    except OSError:
        pass

    actual_size = out_path.stat().st_size
    print(f"[Verify] Size={actual_size:,} (expected {EXPECTED_SIZE:,}). Computing MD5...", flush=True)
    md5 = hashlib.md5()
    with out_path.open("rb") as fh:
        while buf := fh.read(8 * 1024 * 1024):
            md5.update(buf)
    actual_md5 = md5.hexdigest()
    print(f"[Verify] MD5={actual_md5} (expected {EXPECTED_MD5}) -> MATCH={actual_md5 == EXPECTED_MD5}", flush=True)
    if actual_size != EXPECTED_SIZE or actual_md5 != EXPECTED_MD5:
        print("[ERROR] Final archive verification FAILED!", file=sys.stderr, flush=True)
        return 2
    print("[DONE] RDD2022 archive downloaded and MD5-verified!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
