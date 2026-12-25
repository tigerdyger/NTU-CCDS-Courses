"""SC2008 Lab 4: analysis of sampled network packets.

Run: python3 analyze_lab4.py /path/to/Data_2.csv
Plot: add --figure top_pairs.png (matplotlib and SciencePlots required).
"""

import argparse
import csv
from collections import Counter
from pathlib import Path


def load_packets(path):
    """Read FLOW records only; CNTR records are not sampled packets."""
    packets = []
    skipped = Counter()
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        for line_number, row in enumerate(csv.reader(handle), start=1):
            # The practice dataset has an extra trailing empty column.
            if len(row) == 21 and row[-1] == "":
                row = row[:-1]
            if len(row) != 20:
                raise ValueError(
                    f"Line {line_number}: expected 20 columns."
                )
            if row[0] != "FLOW":
                skipped[row[0]] += 1
                continue
            packets.append({
                "ethernet_type": row[6],
                "src_ip": row[9],
                "dst_ip": row[10],
                "protocol": int(row[11]),
                "src_port": int(row[14]),
                "dst_port": int(row[15]),
                "ip_size": int(row[18]),
                "sampling_rate": int(row[19]),
            })
    if not packets:
        raise ValueError("No FLOW records found.")
    return packets, skipped


def top_hosts(packets):
    """Return the five busiest sources and destinations."""
    talkers = Counter()
    listeners = Counter()
    for packet in packets:
        if packet["src_ip"] != "-":
            talkers[packet["src_ip"]] += 1
        if packet["dst_ip"] != "-":
            listeners[packet["dst_ip"]] += 1
    return talkers.most_common(5), listeners.most_common(5)


def summarize_traffic(ip_packets):
    """Summarize 4B-4D for IPv4/IPv6 records sampled at 1 in 2048."""
    protocol_counts = Counter()
    port_counts = Counter()
    total_ip_bytes = 0

    for packet in ip_packets:
        protocol = packet["protocol"]
        protocol_counts[protocol] += 1
        if protocol in (6, 17):
            port_counts[packet["dst_port"]] += 1
        total_ip_bytes += packet["ip_size"]

    percentages = {}
    for protocol, count in protocol_counts.items():
        percentages[protocol] = count / len(ip_packets) * 100
    estimated_mb = total_ip_bytes * 2048 / 1_000_000
    return (
        protocol_counts, percentages, port_counts.most_common(5),
        estimated_mb,
    )


def top_pairs(ip_packets):
    """Count directed source/destination pairs for Exercise 4E."""
    pair_counts = Counter()
    for packet in ip_packets:
        pair = (packet["src_ip"], packet["dst_ip"])
        pair_counts[pair] += 1
    return pair_counts.most_common(5)


def plot_pairs(ranking, output_path):
    """Plot pairs in table order using the SciencePlots style."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    import scienceplots

    values = [count for pair, count in ranking]
    positions = list(range(len(ranking)))
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with plt.style.context(["science", "no-latex"]):
        plt.rcParams.update({
            "font.size": 10,
            "font.serif": ["Times New Roman", "DejaVu Serif"],
            "savefig.bbox": None,
        })
        fig, ax = plt.subplots(figsize=(5.75, 2.6), layout="constrained")
        ax.barh(positions, values, height=0.45,
                color="0.75", edgecolor="0.25", linewidth=0.65)
        ax.set_yticks(positions, [str(i + 1) for i in positions])
        ax.invert_yaxis()
        ax.set(xlim=(0, max(values) * 1.07),
               xlabel="Sampled IP packets", ylabel="Pair")
        ax.xaxis.set_major_locator(MaxNLocator(5, integer=True))
        ax.minorticks_off()
        ax.tick_params(top=False, right=False)
        ax.tick_params(axis="y", length=0)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(False)
        fig.savefig(output_path, dpi=300, facecolor="white")
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="Input CSV file")
    parser.add_argument(
        "--figure", type=Path,
        help="Save chart (requires matplotlib and SciencePlots)",
    )
    args = parser.parse_args()
    packets, skipped = load_packets(args.dataset)
    print(f"FLOW packets: {len(packets):,}")
    print(f"Excluded record types: {dict(skipped)}")
    # Exclude ARP and unrecognised link-layer types from IP analysis.
    ip_packets = [
        packet for packet in packets
        if packet["ethernet_type"].lower() in ("0x0800", "0x86dd")
    ]
    if not ip_packets:
        raise ValueError("No IPv4/IPv6 records found.")
    if any(packet["sampling_rate"] != 2048 for packet in ip_packets):
        raise ValueError("This calculation assumes sampling at 1 in 2048.")
    print(f"IPv4/IPv6 packets for 4B-4E: {len(ip_packets):,}")
    talkers, listeners = top_hosts(packets)
    for title, ranking in (
        ("Top talkers", talkers), ("Top listeners", listeners)
    ):
        print(f"\n{title}")
        for rank, (address, count) in enumerate(ranking, start=1):
            print(f"{rank}. {address:>15}  {count:,} packets")

    protocols, percentages, ports, estimated_mb = summarize_traffic(
        ip_packets
    )
    print("\nIP protocols")
    for protocol, count in protocols.most_common():
        print(f"{protocol}: {count:,} packets "
              f"({percentages[protocol]:.6f}%)")
    print("\nTop TCP/UDP destination ports")
    for rank, (port, count) in enumerate(ports, start=1):
        print(f"{rank}. {port}: {count:,} packets")
    print(f"\nEstimated IP traffic over 15 seconds: "
          f"{estimated_mb:,.6f} MB")

    pairs = top_pairs(ip_packets)
    print("\nTop directed communication pairs")
    for rank, ((src, dst), count) in enumerate(pairs, start=1):
        share = 100 * count / len(ip_packets)
        print(f"{rank}. {src} -> {dst}: {count:,} packets ({share:.4f}%)")
    top_count = sum(count for pair, count in pairs)
    print(f"Top-five pair share: {100 * top_count / len(ip_packets):.4f}%")
    if args.figure:
        plot_pairs(pairs, args.figure)
        print(f"Figure saved to {args.figure}")


if __name__ == "__main__":
    main()
