"""
Run the analytical SQL queries against the built database and produce the
charts this project's LinkedIn posts (and README) are built around.

Design notes (why the charts look the way they do):
  - No dual-axis charts. MRR and MAU are different scales, so they get their
    own subplot each (stacked, sharing the x-axis) instead of being crammed
    onto one plot with two y-axes -- dual axes make it too easy to imply a
    correlation that isn't really there.
  - One hue per chart, used consistently, plus direct value labels instead
    of relying on a legend wherever there's only one series being compared
    across categories.
  - Cohort retention heatmap uses a single-hue sequential ramp (light->dark
    blue) because retention is a magnitude, not a category -- a rainbow
    colormap would make it harder to read, not easier.
"""

import sqlite3
import re
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import seaborn as sns
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "subscription_churn.db"
SQL_DIR = ROOT / "sql"
CHARTS_DIR = ROOT / "outputs" / "charts"
OUTPUTS_DIR = ROOT / "outputs"

# ---- palette (see dataviz skill reference) ----------------------------------
BLUE = "#2a78d6"
ORANGE = "#eb6834"
GOOD = "#0ca30c"
CRITICAL = "#d03b3b"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
SURFACE = "#fcfcfb"
SEQ_RAMP = ["#cde2fb", "#6da7ec", "#256abf", "#0d366b"]  # light -> dark blue


def style_axes(ax):
    ax.set_facecolor(SURFACE)
    for spine in ["top", "right", "left"]:
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_color(INK_MUTED)
    ax.tick_params(colors=INK_SECONDARY, labelsize=9)
    ax.yaxis.grid(True, color=GRIDLINE, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.xaxis.grid(False)


def run_query(conn, path):
    return pd.read_sql_query(path.read_text(), conn)


def run_named_queries(conn, path):
    """Split a SQL file on '-- ==QUERY== <name>' markers and run each block."""
    text = path.read_text()
    parts = re.split(r"-- ==QUERY== (\w+)", text)
    results = {}
    for i in range(1, len(parts), 2):
        name, query = parts[i], parts[i + 1]
        results[name] = pd.read_sql_query(query, conn)
    return results


def chart_mrr_mau_trend(conn):
    df = run_query(conn, SQL_DIR / "03_mau_mrr.sql")
    df["month_start"] = pd.to_datetime(df["month_start"])

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 7), sharex=True)
    fig.patch.set_facecolor(SURFACE)

    ax1.plot(df["month_start"], df["mrr"], color=BLUE, linewidth=2.5)
    ax1.fill_between(df["month_start"], df["mrr"], color=BLUE, alpha=0.08)
    ax1.set_title("Monthly Recurring Revenue (MRR)", fontsize=12, color=INK_PRIMARY, loc="left", weight="bold")
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x/1000:.0f}k"))
    style_axes(ax1)

    ax2.plot(df["month_start"], df["mau"], color=ORANGE, linewidth=2.5)
    ax2.fill_between(df["month_start"], df["mau"], color=ORANGE, alpha=0.08)
    ax2.set_title("Monthly Active Users (MAU, from login events)", fontsize=12, color=INK_PRIMARY, loc="left", weight="bold")
    style_axes(ax2)

    fig.suptitle("Revenue is growing, and so is usage -- but check they move together",
                 fontsize=10, color=INK_SECONDARY, x=0.01, ha="left", y=0.995)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(CHARTS_DIR / "01_mrr_mau_trend.png", dpi=200, facecolor=SURFACE)
    plt.close(fig)
    return df


def chart_churn_rate_trend(conn):
    df = run_query(conn, SQL_DIR / "04_churn_window_functions.sql")
    df["month_start"] = pd.to_datetime(df["month_start"])
    # First observed month has a tiny base (a handful of users) and is noisy;
    # exclude it from the chart so one outlier doesn't compress the y-axis.
    plot_df = df[df["active_at_start_of_month"] >= 30]

    fig, ax = plt.subplots(figsize=(9, 4.5))
    fig.patch.set_facecolor(SURFACE)
    ax.plot(plot_df["month_start"], plot_df["logo_churn_rate_pct"], color=BLUE, linewidth=2.5, marker="o", markersize=4)
    avg = plot_df["logo_churn_rate_pct"].mean()
    ax.axhline(avg, color=INK_MUTED, linewidth=1, linestyle="--")
    ax.text(plot_df["month_start"].iloc[-1], avg, f"  avg {avg:.1f}%", color=INK_SECONDARY, fontsize=9, va="center")
    ax.set_title("Month-over-Month Logo Churn Rate", fontsize=12, color=INK_PRIMARY, loc="left", weight="bold")
    ax.yaxis.set_major_formatter(mticker.PercentFormatter())
    style_axes(ax)
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "02_monthly_churn_rate.png", dpi=200, facecolor=SURFACE)
    plt.close(fig)
    return df


def chart_cohort_retention(conn):
    df = run_query(conn, SQL_DIR / "05_cohort_retention.sql")
    matrix = df.pivot(index="cohort_month", columns="months_since_signup", values="retention_pct")
    matrix.to_csv(OUTPUTS_DIR / "cohort_retention_matrix.csv")

    cmap = sns.color_palette([SEQ_RAMP[0], SEQ_RAMP[1], SEQ_RAMP[2], SEQ_RAMP[3]], as_cmap=True)

    fig, ax = plt.subplots(figsize=(10, 0.4 * len(matrix) + 2))
    fig.patch.set_facecolor(SURFACE)
    sns.heatmap(
        matrix, annot=True, fmt=".0f", cmap=cmap, linewidths=1, linecolor=SURFACE,
        cbar_kws={"label": "% of cohort retained", "format": mticker.PercentFormatter()},
        annot_kws={"size": 7, "color": INK_PRIMARY}, ax=ax, vmin=0, vmax=100,
    )
    ax.set_title("Cohort Retention Matrix -- % of each signup cohort still subscribed, by month",
                 fontsize=12, color=INK_PRIMARY, loc="left", weight="bold", pad=14)
    ax.set_xlabel("Months since signup", color=INK_SECONDARY, fontsize=10)
    ax.set_ylabel("Signup cohort", color=INK_SECONDARY, fontsize=10)
    ax.tick_params(colors=INK_SECONDARY, labelsize=8)
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "03_cohort_retention_heatmap.png", dpi=200, facecolor=SURFACE)
    plt.close(fig)
    return matrix


def _driver_bar(ax, df, cat_col, title):
    df = df.sort_values("churn_rate_pct", ascending=False)
    bars = ax.bar(df[cat_col], df["churn_rate_pct"], color=BLUE, width=0.55)
    ax.bar_label(bars, fmt="%.0f%%", color=INK_PRIMARY, fontsize=9, padding=3)
    ax.set_title(title, fontsize=11, color=INK_PRIMARY, loc="left", weight="bold")
    ax.set_ylim(0, max(df["churn_rate_pct"]) * 1.25)
    style_axes(ax)
    ax.tick_params(axis="x", labelrotation=0, labelsize=8.5)


def chart_churn_drivers(conn):
    results = run_named_queries(conn, SQL_DIR / "06_churn_drivers.sql")

    fig, axes = plt.subplots(1, 3, figsize=(13, 4.5))
    fig.patch.set_facecolor(SURFACE)

    _driver_bar(axes[0], results["churn_by_plan_tier"], "plan_tier", "Cumulative churn by plan tier")
    _driver_bar(axes[1], results["churn_by_acquisition_channel"], "acquisition_channel", "Cumulative churn by acquisition channel")
    _driver_bar(axes[2], results["churn_by_month1_engagement"], "month1_engagement", "Cumulative churn by month-1 engagement")

    fig.suptitle("What predicts churn? Month-1 engagement is the strongest signal here",
                 fontsize=10, color=INK_SECONDARY, x=0.01, ha="left")
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(CHARTS_DIR / "04_churn_drivers.png", dpi=200, facecolor=SURFACE)
    plt.close(fig)
    return results


def main():
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    sns.set_theme(style="white")
    plt.rcParams["font.family"] = "sans-serif"

    try:
        mrr_mau = chart_mrr_mau_trend(conn)
        churn = chart_churn_rate_trend(conn)
        cohort = chart_cohort_retention(conn)
        drivers = chart_churn_drivers(conn)

        print("Charts written to", CHARTS_DIR)
        print("\n--- Headline numbers ---")
        print(f"Latest MRR: ${mrr_mau['mrr'].iloc[-1]:,.0f}  |  Latest MAU: {mrr_mau['mau'].iloc[-1]:,}")
        print(f"Average monthly logo churn rate: {churn[churn['active_at_start_of_month'] >= 30]['logo_churn_rate_pct'].mean():.1f}%")
        print(f"Month-1 retention (all cohorts avg): {cohort[0].mean():.1f}%")
        print(f"Month-12 retention (cohorts old enough to measure): {cohort[12].dropna().mean():.1f}%")
        for name, d in drivers.items():
            top = d.iloc[0]
            print(f"{name}: highest-churn segment = {top.iloc[0]} at {top['churn_rate_pct']}%")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
