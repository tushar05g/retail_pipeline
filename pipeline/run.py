import argparse
import time

from . import clean, extract


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-db", action="store_true",
                        help="stop after cleaning, do not touch MySQL")
    args = parser.parse_args()
    start = time.time()

    print("[1/4] raw: read source and save untouched copy")
    raw = extract.read_source()
    extract.save_raw(raw)
    print(f"      rows read: {len(raw):,}")

    print("[2/4] silver: clean (R1-R8)")
    fact, issues, stats = clean.run_all(raw)
    clean.save_silver(fact, issues)
    for k, v in stats.items():
        print(f"      {k:36s} {v:>12,}")

    if args.no_db:
        print("skipping MySQL (--no-db)")
    else:
        from . import load
        print("[3/4] gold: load star schema into MySQL")
        counts = load.load_all(fact, issues)
        for table, n in counts.items():
            print(f"      {table:22s} {n:>12,}")

    print(f"[4/4] done in {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
