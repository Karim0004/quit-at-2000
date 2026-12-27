"""How often do chess players stop for the night after a win, by the rating it left them with?

Reads a lichess_db_standard_rated_<month>.pgn.zst file from this folder (database.lichess.org,
free to use). The first run keeps the ratings and times of the games it uses in games_<month>.npz,
so the next ones take about a minute.

"Stopped" means no other rated game, at any speed, for three hours.

    python quit_at_2000.py 2026-10.head3gb              # the first 3 GB of a month works too
    python quit_at_2000.py 2026-10.head3gb --line 1800  # the same tables around another rating
"""

import argparse
import calendar
import csv
import hashlib
import multiprocessing as mp
import pathlib
import re
import time

import numpy as np
import zstandard

HERE = pathlib.Path(__file__).resolve().parent
WORKERS = min(8, mp.cpu_count())
CHUNK = 1 << 24
GAP = 3 * 3600        # seconds without a game that count as stopping
MAX_CHANGE = 12       # new accounts move by more than this per game, and their ratings jump around
NEVER = 1 << 40

GAME_START = b"\n\n[Event "
TAG = re.compile(rb'\[(\w+) "([^"]*)"\]')
SPEEDS = [b"UltraBullet", b"Bullet", b"Blitz", b"Rapid", b"Classical", b"Correspondence"]
USED = (1, 2, 3)      # bullet, blitz and rapid
RESULTS = {b"1-0": 1, b"0-1": -1, b"1/2-1/2": 0}
COLUMNS = ["time", "speed", "result", "white", "black", "white_elo", "black_elo", "white_diff", "black_diff"]


def blocks(path: pathlib.Path):
    """Pieces of the unpacked file, each cut between two games."""
    left = b""
    with open(path, "rb") as fh:
        reader = zstandard.ZstdDecompressor(max_window_size=2**31).stream_reader(fh)
        while True:
            try:
                block = reader.read(CHUNK)
            except zstandard.ZstdError:
                block = b""  # only part of the month was downloaded
            if not block:
                break
            block = left + block
            cut = max(0, block.rfind(GAME_START))
            if cut:
                yield block[:cut]
            left = block[cut:]
    yield left


def player_number(name: bytes) -> int:
    return int.from_bytes(hashlib.blake2b(name.lower(), digest_size=7).digest(), "big")


def read_share(job: tuple) -> tuple[np.ndarray, int]:
    """Every WORKERS-th block of the file. Each worker unpacks all of it and reads only its own blocks."""
    path, share = job
    rows, seen = [], 0
    for i, block in enumerate(blocks(path)):
        if i % WORKERS != share:
            continue
        for game in block.split(GAME_START):
            head, found, _ = game.partition(b"\n\n")
            if not found:
                continue
            seen += 1
            tags = dict(TAG.findall(head))
            event = head[: head.find(b"\n")]
            if b"BOT" in (tags.get(b"WhiteTitle"), tags.get(b"BlackTitle")) or tags.get(b"Result") not in RESULTS:
                continue
            try:
                ratings = [int(tags[k]) for k in (b"WhiteElo", b"BlackElo", b"WhiteRatingDiff", b"BlackRatingDiff")]
            except (KeyError, ValueError):
                continue
            day, clock = tags[b"UTCDate"].split(b"."), tags[b"UTCTime"].split(b":")
            when = calendar.timegm((*map(int, day), *map(int, clock)))
            speed = next((k for k, s in enumerate(SPEEDS) if s in event), 5)
            rows.append((when, speed, RESULTS[tags[b"Result"]], player_number(tags[b"White"]), player_number(tags[b"Black"]), *ratings))
    return np.array(rows, dtype=np.int64).reshape(-1, len(COLUMNS)), seen


def load(month: str) -> dict:
    saved = HERE / f"games_{month}.npz"
    if not saved.exists():
        path = HERE / f"lichess_db_standard_rated_{month}.pgn.zst"
        started = time.time()
        print(f"reading {path.name}, once", flush=True)
        with mp.Pool(WORKERS) as pool:
            parts = pool.map(read_share, [(path, k) for k in range(WORKERS)])
        table = np.concatenate([rows for rows, _ in parts])
        if not len(table):
            raise SystemExit(f"no games to use in {path.name}, check the download")
        np.savez_compressed(saved, seen=sum(n for _, n in parts), **{c: table[:, k] for k, c in enumerate(COLUMNS)})
        print(f"done in {time.time() - started:,.0f}s")
    with np.load(saved) as z:
        return {name: z[name] for name in z.files}


def by_player(games: dict) -> dict:
    """Two rows per game, one for each player, in the order each player played them."""
    when = np.tile(games["time"], 2)
    player = np.concatenate([games["white"], games["black"]])
    order = np.lexsort((when, player))
    rows = {"time": when[order], "player": player[order], "speed": np.tile(games["speed"], 2)[order]}
    rows["before"] = np.concatenate([games["white_elo"], games["black_elo"]])[order]
    rows["change"] = np.concatenate([games["white_diff"], games["black_diff"]])[order]
    rows["after"] = rows["before"] + rows["change"]
    rows["won"] = np.concatenate([games["result"], -games["result"]])[order] == 1
    until_next = np.full(len(order), NEVER)
    same = rows["player"][1:] == rows["player"][:-1]
    until_next[:-1][same] = np.diff(rows["time"])[same]
    rows["until_next"] = until_next
    rows["stopped"] = until_next > GAP
    return rows


def crossed(rows: dict, wins: np.ndarray, line: int) -> dict:
    """The wins that took somebody over the line, and how many were under it again later.

    For the ones who played on it looks at the end of the same session. For the ones who
    stopped it looks at the end of their next session at that speed.
    """
    after, speed, player = rows["after"], rows["speed"], rows["player"]
    ends = np.flatnonzero(rows["stopped"])
    too_late = rows["time"].max() - GAP
    over = np.flatnonzero(wins & (rows["before"] < line) & (after >= line))
    out = {"crossed": len(over), "stopped": int(rows["stopped"][over].sum())}
    for name in ("played on", "came back"):
        out[name], out[name + ", under"] = 0, 0
    for i in over:
        first = i + 1
        stopped = rows["stopped"][i]
        if stopped:
            while first < len(after) and player[first] == player[i] and speed[first] != speed[i]:
                first += 1
            if first == len(after) or player[first] != player[i]:
                continue
        end = ends[np.searchsorted(ends, first)]
        if rows["time"][end] >= too_late:
            continue
        ratings = after[first : end + 1][speed[first : end + 1] == speed[i]]
        name = "came back" if stopped else "played on"
        out[name] += 1
        out[name + ", under"] += int(len(ratings) > 0 and ratings[-1] < line)
    return out


def save(path: pathlib.Path, header: list, lines: list) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([header, *lines])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("month", help="for example 2026-10, or 2026-10.head3gb")
    ap.add_argument("--line", type=int, default=2000, help="the rating to look around (2000)")
    args = ap.parse_args()

    games = load(args.month)
    rows = by_player(games)
    after, stopped = rows["after"], rows["stopped"]
    # the last three hours are left out, because the file ends before their three hours are up
    in_time = rows["time"] < rows["time"].max() - GAP
    wins = rows["won"] & in_time & np.isin(rows["speed"], USED) & (np.abs(rows["change"]) <= MAX_CHANGE)
    print(f"{int(games['seen']):,} games in the file, {len(games['time']):,} used, {len(np.unique(rows['player'])):,} players, {wins.sum():,} wins")

    def stops(low: int, high: int) -> tuple[int, int]:
        """How many wins left a player on a rating from low up to just under high, and how many of them stopped."""
        here = wins & (after >= low) & (after < high)
        return int(here.sum()), int(stopped[here].sum())

    print(f"\nHow many stop after a win, around {args.line}\n{'new rating':>12}{'wins':>10}{'stopped':>10}")
    for low in range(args.line - 25, args.line + 25, 5):
        n, k = stops(low, low + 5)
        print(f"{low:>7}-{low + 4}{n:>10,}{k / max(n, 1):>10.1%}")
    for rating in (args.line - 1, args.line):
        n, k = stops(rating, rating + 1)
        print(f"{f'only {rating}':>12}{n:>10,}{k / max(n, 1):>10.1%}")

    print(f"\nEvery round number, 5 points under it and 5 points from it up\n{'line':>6}{'under':>9}{'over':>9}{'times':>8}")
    table = []
    for line in range(1000, 2550, 50):
        (n1, k1), (n2, k2) = stops(line - 5, line), stops(line, line + 5)
        if min(n1, n2) < 300 or not k1:
            continue
        table.append([line, n1, k1, n2, k2])
        print(f"{line:>6}{k1 / n1:>9.1%}{k2 / n2:>9.1%}{(k2 / n2) / (k1 / n1):>8.2f}")
    save(HERE / f"round_numbers_{args.month}.csv", ["line", "wins_under", "stopped_under", "wins_over", "stopped_over"], table)
    save(HERE / f"stops_{args.month}.csv", ["rating", "wins", "stopped"], [[low, *stops(low, low + 5)] for low in range(1000, 2550, 5)])

    c = crossed(rows, wins, args.line)
    print(f"\n{c['crossed']:,} wins took somebody over {args.line}, and {c['stopped'] / max(c['crossed'], 1):.1%} of them stopped there")
    for name, when in (("played on", "at the end of the same session"), ("came back", "at the end of their next session")):
        print(f"  {name}: {c[name + ', under'] / max(c[name], 1):.1%} were under {args.line} {when} ({c[name]:,} counted)")

    # two days to come back in, so only the ones who stopped early enough in the file
    early = rows["time"] < rows["time"].max() - 48 * 3600
    here = wins & early & stopped & (after >= args.line) & (after < args.line + 5)
    if here.any():
        print(f"\nStopped at {args.line}-{args.line + 4} and played again within two days: {(rows['until_next'][here] <= 48 * 3600).mean():.1%} of {here.sum():,}")


if __name__ == "__main__":
    main()
