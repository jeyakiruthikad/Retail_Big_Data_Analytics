"""Retail Intelligence Dashboard over the Hadoop output in results.txt.

Parsing, rankings and the 10% sales-drop rule mirror dashboard.py.
"""
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from pdf_report import build_pdf

ROOT = Path(__file__).parent
TEAL, AMBER, RED, GREY = "#176B87", "#D98E04", "#B42318", "#A9C1CB"

st.set_page_config(page_title="Retail Intelligence", page_icon="📊", layout="wide")
st.markdown("""<style>
[data-testid="stMetric"] {background:#fff; border:1px solid #DCE5E9; border-left:4px solid #176B87;
 border-radius:8px; padding:14px 16px;}
h1 {letter-spacing:-.02em;} h3 {margin-top:.6rem;}
</style>""", unsafe_allow_html=True)


def inr(value):
    """Indian digit grouping: 12345678 -> ₹1,23,45,678"""
    sign, digits = ("-" if value < 0 else ""), str(abs(int(round(value))))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}₹{','.join(groups + [tail])}"


def short(value):
    if abs(value) >= 1e7:
        return f"₹{value / 1e7:,.2f} Cr"
    if abs(value) >= 1e5:
        return f"₹{value / 1e5:,.2f} L"
    return inr(value)


@st.cache_data
def load_results(path, modified):
    records = []
    with open(path, encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue
            key, value = line.strip().split("\t", 1)
            metric, name = key.split("|", 1)
            records.append([metric, name, int(value)])
    return pd.DataFrame(records, columns=["Metric", "Name", "Value"])


@st.cache_data
def load_categories(path, modified):
    """Product to category lookup only. No sales figures are taken from the CSV."""
    pairs = pd.read_csv(path, usecols=["product_name", "category"]).dropna().drop_duplicates()
    if pairs["product_name"].duplicated().any():
        return {}
    return dict(zip(pairs["product_name"], pairs["category"]))


try:
    source = ROOT / "results.txt"
    df = load_results(str(source), source.stat().st_mtime)
except FileNotFoundError:
    st.error("results.txt was not found. Place it next to app.py.")
    st.stop()
except ValueError:
    st.error("results.txt is not in the 'METRIC|Name<TAB>Value' format.")
    st.stop()


def get_metric(metric):
    return df[df["Metric"] == metric].copy()


stores, products, revenue_p, categories = map(get_metric, ["STORE", "PRODUCT", "PRODUCT_REVENUE", "CATEGORY"])
hourly, daily = get_metric("HOUR").sort_values("Name"), get_metric("DAY").sort_values("Name")
totals = get_metric("TOTAL").set_index("Name")["Value"]
if any(d.empty for d in [stores, products, revenue_p, categories, hourly, daily]) or not {
        "Revenue", "Transactions"} <= set(totals.index):
    st.error("results.txt is incomplete. Re-run the Hadoop job and copy the full output.")
    st.stop()

revenue, transactions = int(totals["Revenue"]), int(totals["Transactions"])
units = int(products["Value"].sum())
period = f"{daily['Name'].iloc[0]} to {daily['Name'].iloc[-1]}"

daily["Change_Percent"] = daily["Value"].pct_change() * 100
alerts = daily[daily["Change_Percent"] <= -10]


def severity(change):
    drop = abs(change)
    return "Critical" if drop >= 30 else "High" if drop >= 20 else "Moderate"


product_table = products[["Name", "Value"]].rename(columns={"Value": "Units"}).merge(
    revenue_p[["Name", "Value"]].rename(columns={"Value": "Revenue"}), on="Name")
product_table["Revenue per unit"] = product_table["Revenue"] / product_table["Units"]
product_table["Share %"] = product_table["Revenue"] / revenue * 100

csv = ROOT / "retail_sales.csv"
try:
    lookup = load_categories(str(csv), csv.stat().st_mtime)
except (FileNotFoundError, ValueError):
    lookup = {}
product_table["Category"] = product_table["Name"].map(lookup)
# Use the lookup only if it reproduces the Hadoop category totals exactly
has_categories = product_table.groupby("Category")["Revenue"].sum().to_dict() == dict(
    zip(categories["Name"], categories["Value"]))

ranked = stores.sort_values("Value", ascending=False).reset_index(drop=True)
top_n = max(1, round(len(ranked) * 0.2))
top_share = ranked["Value"].head(top_n).sum() / revenue * 100
best_cat, best_prod = categories.loc[categories["Value"].idxmax()], product_table.loc[product_table["Revenue"].idxmax()]
most_units = product_table.loc[product_table["Units"].idxmax()]
best_day, worst_day = daily.loc[daily["Value"].idxmax()], daily.loc[daily["Value"].idxmin()]
peak, low = hourly.loc[hourly["Value"].idxmax()], hourly.loc[hourly["Value"].idxmin()]

insights = [
    f"{best_cat['Name']} is the largest category at {best_cat['Value'] / revenue:.1%} of revenue.",
    f"{best_prod['Name']} earns the most ({best_prod['Share %']:.1f}% of revenue), while "
    f"{most_units['Name']} sells the most units ({most_units['Units']:,}).",
    f"The top {top_n} stores (20% of stores) contribute {top_share:.1f}% of revenue.",
    f"Daily revenue ranged from {short(worst_day['Value'])} on {worst_day['Name']} to "
    f"{short(best_day['Value'])} on {best_day['Name']}.",
    f"Across all days combined, hour {peak['Name']}:00 earned the most and {low['Name']}:00 the least "
    f"({(peak['Value'] / low['Value'] - 1):.1%} apart).",
    f"{len(alerts)} day(s) fell by 10% or more from the previous day.",
]

kpis = [
    ("Total revenue", short(revenue), inr(revenue)),
    ("Transactions", f"{transactions:,}", "Valid transactions counted by the mapper"),
    ("Average transaction value", inr(revenue / transactions), "Revenue ÷ transactions"),
    ("Units sold", f"{units:,}", "Sum of product quantities"),
    ("Units per transaction", f"{units / transactions:.2f}", "Units ÷ transactions"),
    ("Average daily revenue", short(revenue / len(daily)), f"Across {len(daily)} days"),
    ("Average revenue per store", short(revenue / len(stores)), f"Across {len(stores)} stores"),
    ("Products", f"{len(products)}", f"In {len(categories)} categories"),
]


def chart(fig, height=400, legend=False):
    fig.update_layout(height=height, showlegend=legend, margin=dict(l=8, r=8, t=30, b=8),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#fff",
                      legend=dict(orientation="h", y=1.12, title=None))
    st.plotly_chart(fig, width="stretch")


def bars(data, x, y, title, horizontal=False, color=TEAL):
    """Zero-based bar chart of rupee values in crore, with exact INR on hover."""
    plot = data.assign(Crore=data[y] / 1e7, Exact=data[y].map(inr))
    fig = px.bar(plot, x="Crore" if horizontal else x, y=x if horizontal else "Crore",
                 orientation="h" if horizontal else "v", custom_data=["Exact"],
                 labels={"Crore": title, x: ""})
    fig.update_traces(marker_color=color, hovertemplate=(
        "%{y}" if horizontal else "%{x}") + "<br>%{customdata[0]}<extra></extra>")
    (fig.update_yaxes if horizontal else fig.update_xaxes)(type="category")
    if horizontal:
        fig.update_yaxes(autorange="reversed")
    return fig


def table(data):
    formats = {c: inr for c in ["Value", "Revenue", "Revenue per unit", "Vs store average"] if c in data}
    formats.update({c: "{:.2f}%" for c in ["Share %", "Change_Percent"] if c in data})
    st.dataframe(data.style.format(formats, na_rep="–"), hide_index=True, width="stretch")


def show_alerts():
    if alerts.empty:
        worst = daily["Change_Percent"].min()
        detail = f" The largest day-to-day fall was {abs(worst):.2f}%." if worst < 0 else ""
        st.success("No day fell by 10% or more from the previous day." + detail)
    for row in alerts.itertuples():
        level = severity(row.Change_Percent)
        previous = row.Value / (1 + row.Change_Percent / 100)
        box = st.warning if level == "Moderate" else st.error
        box(f"**{level}: {row.Name}** fell {abs(row.Change_Percent):.2f}%, from {inr(previous)} to "
            f"{inr(row.Value)} (down {inr(previous - row.Value)}).")


def overview():
    st.title("Executive overview")
    for start in (0, 4):
        for col, (label, value, note) in zip(st.columns(4), kpis[start:start + 4]):
            col.metric(label, value, help=note)
    st.subheader("Business insights")
    for item in insights:
        st.markdown(f"- {item}")
    st.subheader("Revenue contribution by category")
    chart(bars(categories.sort_values("Value", ascending=False), "Name", "Value", "Revenue (₹ crore)"))
    show_alerts()


def store_page():
    st.title("Store performance")
    count = st.sidebar.slider("Stores in ranking", 5, 25, 10)
    order = st.sidebar.radio("Ranking", ["Highest revenue", "Lowest revenue"])
    pick = stores.nlargest if order == "Highest revenue" else stores.nsmallest
    st.metric(f"Revenue share of top {top_n} stores", f"{top_share:.1f}%")
    chart(bars(pick(count, "Value"), "Name", "Value", "Revenue (₹ crore)", horizontal=True), max(350, count * 28))
    st.subheader("Compare stores")
    chosen = st.multiselect("Choose 2 to 6 stores", sorted(stores["Name"]),
                            default=ranked["Name"].head(2).tolist(), max_selections=6)
    if len(chosen) < 2:
        st.info("Select at least two stores to compare them.")
        return
    data = ranked.assign(Rank=ranked["Value"].rank(ascending=False, method="min").astype(int))
    data = data[data["Name"].isin(chosen)]
    average = revenue / len(stores)
    fig = bars(data, "Name", "Value", "Revenue (₹ crore)")
    fig.add_hline(y=average / 1e7, line_dash="dash", line_color=AMBER, annotation_text="All-store average")
    chart(fig)
    table(data.assign(**{"Share %": data["Value"] / revenue * 100, "Vs store average": data["Value"] - average})
          [["Rank", "Name", "Value", "Share %", "Vs store average"]])


def product_page():
    st.title("Products and categories")
    data = product_table
    if has_categories:
        names = sorted(categories["Name"])
        data = data[data["Category"].isin(st.sidebar.multiselect("Category", names, default=names))]
    measure = st.sidebar.radio("Rank products by", ["Revenue", "Units"])
    if data.empty:
        st.info("No products match. Select at least one category in the sidebar.")
        return
    data = data.sort_values(measure, ascending=False)
    if measure == "Revenue":
        fig = bars(data, "Name", "Revenue", "Revenue (₹ crore)", horizontal=True)
    else:
        fig = px.bar(data, x="Units", y="Name", orientation="h", labels={"Name": ""})
        fig.update_traces(marker_color=TEAL)
        fig.update_yaxes(autorange="reversed")
    chart(fig, max(300, len(data) * 27))
    st.subheader("Volume against value")
    st.caption("Right means more units; higher means more revenue per unit (log scale).")
    fig = px.scatter(data, x="Units", y="Revenue per unit", log_y=True, hover_name="Name",
                     color="Category" if has_categories else None,
                     hover_data={"Units": ":,", "Revenue per unit": ":,.0f", "Category": False})
    fig.update_traces(marker_size=13)
    fig.update_yaxes(tickprefix="₹")
    chart(fig, legend=has_categories)
    table(data[["Name"] + (["Category"] if has_categories else []) + ["Units", "Revenue", "Revenue per unit", "Share %"]])


def time_page():
    st.title("Daily and hourly performance")
    dates = daily["Name"].tolist()
    start, end = (st.sidebar.select_slider("Date range (daily view)", dates, value=(dates[0], dates[-1]))
                  if len(dates) > 1 else (dates[0], dates[0]))
    first, last = st.sidebar.slider("Hours (hourly view)", 0, 23, (0, 23))
    shown = daily[daily["Name"].between(start, end)]
    st.subheader("Daily revenue")
    st.metric("Revenue in selected dates", short(shown["Value"].sum()))
    colors = [RED if c <= -10 else TEAL for c in shown["Change_Percent"]]
    chart(bars(shown, "Name", "Value", "Revenue (₹ crore)", color=colors))
    st.caption("Red bars mark a fall of 10% or more. Change is measured against the previous day.")
    table(shown[["Name", "Value", "Change_Percent"]])
    st.subheader("Revenue by hour, all days combined")
    hours = hourly[hourly["Name"].astype(int).between(first, last)]
    if hours.empty:
        st.info("No sales are recorded for the selected hours.")
    else:
        colors = [TEAL if h == peak["Name"] else GREY for h in hours["Name"]]
        chart(bars(hours, "Name", "Value", "Revenue (₹ crore)", color=colors))


def alert_page():
    st.title("Sales-drop alerts")
    st.write("An alert is raised when a day's revenue is at least 10% below the previous day's. "
             "Severity: Moderate 10% to under 20%, High 20% to under 30%, Critical 30% or more. "
             "The data shows that a fall happened, not why.")
    show_alerts()


def report_page():
    st.title("Reports center")
    st.caption("Reports cover the full period. Sidebar filters on other pages do not change them.")
    files = {
        "top_stores": stores.nlargest(10, "Value"), "bottom_stores": stores.nsmallest(10, "Value"),
        "top_products": products.nlargest(10, "Value"), "daily_sales": daily, "sales_alerts": alerts,
        "category_revenue": categories, "hourly_sales": hourly, "product_performance": product_table,
    }
    rows = lambda head, data: [head] + [[n, inr(v)] for n, v in zip(data["Name"], data["Value"])]
    pdf = build_pdf(period, [(k, v) for k, v, _ in kpis], insights, [
        ("Sales-drop alerts", [["Date", "Change", "Severity"]] + (
            [[r.Name, f"{r.Change_Percent:.2f}%", severity(r.Change_Percent)] for r in alerts.itertuples()]
            or [["None", "-", "-"]])),
        ("Daily revenue", rows(["Date", "Revenue"], daily)),
        ("Category revenue", rows(["Category", "Revenue"], categories)),
        ("Top 10 stores", rows(["Store", "Revenue"], files["top_stores"])),
        ("Bottom 10 stores", rows(["Store", "Revenue"], files["bottom_stores"])),
        ("Product performance", [["Product", "Units", "Revenue"]] + [
            [r.Name, f"{r.Units:,}", inr(r.Revenue)] for r in product_table.sort_values("Revenue", ascending=False).itertuples()]),
        ("Hourly revenue (all days)", rows(["Hour", "Revenue"], hourly)),
    ])
    st.download_button("Download consolidated PDF", pdf, "retail_intelligence_report.pdf",
                       "application/pdf", type="primary", on_click="ignore")
    st.subheader("CSV downloads")
    cols = st.columns(2)
    for i, (name, data) in enumerate(files.items()):
        cols[i % 2].download_button(name.replace("_", " ").capitalize(), data.to_csv(index=False).encode("utf-8"),
                                    f"{name}.csv", "text/csv", on_click="ignore", width="stretch")


page = st.navigation([
    st.Page(overview, title="Overview", icon=":material/dashboard:", default=True),
    st.Page(store_page, title="Stores", icon=":material/store:", url_path="stores"),
    st.Page(product_page, title="Products", icon=":material/inventory_2:", url_path="products"),
    st.Page(time_page, title="Daily and hourly", icon=":material/schedule:", url_path="time"),
    st.Page(alert_page, title="Alerts", icon=":material/warning:", url_path="alerts"),
    st.Page(report_page, title="Reports", icon=":material/download:", url_path="reports"),
])
st.sidebar.caption(f"Retail Intelligence. Data: {period}")
page.run()
