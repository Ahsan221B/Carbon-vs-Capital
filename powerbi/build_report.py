"""Build the Power BI report as a .pbix file without Power BI Desktop.

I have no Windows computer, so I describe the five pages here and upload the
result to the Power BI service. The file holds no data. It only points to the
semantic model, which is described in powerbi/model/.

    python powerbi/build_report.py <semantic model id> <numeric model id> report.pbix
"""

import hashlib
import itertools
import json
import sys
import zipfile

DS, MID, OUT = "model-id", 0, None
if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    DS, MID, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
INK, BG, CARD, HOT, LIGHT, GREY, MID_, LINE = (
    "#161616",
    "#F7F5EE",
    "#FFFFFF",
    "#FF6A1A",
    "#FFC9A8",
    "#B9B5A8",
    "#67655F",
    "#D2CFC6",
)
K = "Key figures"
n = itertools.count(1)
lit = lambda v: {"expr": {"Literal": {"Value": v}}}
S = lambda t: lit("'" + t.replace("'", "''") + "'")
D = lambda x: lit(f"{x}D")
B = lambda b: lit("true" if b else "false")
COL = lambda c: {"solid": {"color": S(c)}}
FONT = S("'Segoe UI Semibold', wf_segoe-ui_semibold, helvetica, arial, sans-serif")


class F:
    def __init__(s, e, p, kind="c", agg=None, name=None):
        s.e, s.p, s.k, s.a, s.n = e, p, kind, agg, name

    def ref(s):
        b = f"{s.e}.{s.p}"
        return b if s.a is None else {0: "Sum", 1: "Avg", 3: "Min", 4: "Max"}[s.a] + f"({b})"

    def col(s, src):
        return {("Measure" if s.k == "m" else "Column"): {"Expression": {"SourceRef": src}, "Property": s.p}}

    def ex(s, src):
        return s.col(src) if s.a is None else {"Aggregation": {"Expression": s.col(src), "Function": s.a}}


m = lambda p, name=None: F(K, p, "m", None, name)
c = F


def query(fs, order=None):
    ents = []
    [ents.append(f.e) for f in fs if f.e not in ents]
    al = {e: f"t{i}" for i, e in enumerate(ents)}
    q = {
        "Version": 2,
        "From": [{"Name": al[e], "Entity": e, "Type": 0} for e in ents],
        "Select": [
            {**f.ex({"Source": al[f.e]}), "Name": f.ref(), "NativeReferenceName": f.n or f.p} for f in fs
        ],
    }
    if order:
        f, d = order
        q["OrderBy"] = [{"Direction": d, "Expression": f.ex({"Source": al[f.e]})}]
    return q


def infilter(f, vals, neg=False):
    cond = {
        "In": {"Expressions": [f.col({"Source": "x"})], "Values": [[{"Literal": {"Value": v}}] for v in vals]}
    }
    return {
        "name": f"Filter{next(n)}",
        "expression": f.col({"Entity": f.e}),
        "filter": {
            "Version": 2,
            "From": [{"Name": "x", "Entity": f.e, "Type": 0}],
            "Where": [{"Condition": {"Not": {"Expression": cond}} if neg else cond}],
        },
        "type": "Categorical",
        "howCreated": 1,
    }


def topn(f, by, k):
    fr = [{"Name": "x", "Entity": f.e, "Type": 0}]
    if by.e != f.e:
        fr.append({"Name": "y", "Entity": by.e, "Type": 0})
    sub = {
        "Version": 2,
        "From": fr,
        "Select": [{**f.col({"Source": "x"}), "Name": "field"}],
        "OrderBy": [{"Direction": 2, "Expression": by.ex({"Source": "x" if by.e == f.e else "y"})}],
        "Top": k,
    }
    return {
        "name": f"Filter{next(n)}",
        "expression": f.col({"Entity": f.e}),
        "filter": {
            "Version": 2,
            "From": [
                {"Name": "subquery", "Expression": {"Subquery": {"Query": sub}}, "Type": 2},
                {"Name": "x", "Entity": f.e, "Type": 0},
            ],
            "Where": [
                {
                    "Condition": {
                        "In": {
                            "Expressions": [f.col({"Source": "x"})],
                            "Table": {"SourceRef": {"Source": "subquery"}},
                        }
                    }
                }
            ],
        },
        "type": "TopN",
        "howCreated": 1,
    }


def vis(
    t,
    x,
    y,
    w,
    h,
    roles=None,
    objects=None,
    title=None,
    filters=(),
    order=None,
    box=True,
    names=None,
    extra=None,
):
    nm = hashlib.md5(f"{t}{x}{y}{next(n)}".encode()).hexdigest()[:20]
    sv = {"visualType": t, "drillFilterOtherVisuals": True}
    if roles:
        fs = []
        for v in roles.values():
            for f in v:
                if f.ref() not in [g.ref() for g in fs]:
                    fs.append(f)
        sv["projections"] = {
            r: [
                {
                    "queryRef": f.ref(),
                    **({"active": True} if r in ("Category", "Series") or t == "slicer" else {}),
                }
                for f in v
            ]
            for r, v in roles.items()
        }
        sv["prototypeQuery"] = query(fs, order)
        cp = {f.ref(): {"displayName": f.n} for f in fs if f.n}
        if cp:
            sv["columnProperties"] = cp
        if order:
            sv["hasDefaultSort"] = True
    if objects:
        sv["objects"] = objects
    vc = {
        "background": [{"properties": {"show": B(box), "color": COL(CARD), "transparency": D(0)}}],
        "border": [{"properties": {"show": B(box), "color": COL(INK), "radius": D(12), "width": D(2)}}],
        "visualHeader": [{"properties": {"show": B(False)}}],
        "padding": [
            {
                "properties": {
                    k: D((4 if t == "slicer" else 10) if box else 0)
                    for k in ("top", "bottom", "left", "right")
                }
            }
        ],
    }
    vc["title"] = [
        {
            "properties": {
                "show": B(bool(title)),
                **(
                    {
                        "text": S(title),
                        "fontSize": D(13),
                        "bold": B(True),
                        "fontColor": COL(INK),
                        "fontFamily": FONT,
                    }
                    if title
                    else {}
                ),
            }
        }
    ]
    if t == "textbox":
        vc["visualHeader"] = [{"properties": {"show": B(False)}}]
    sv["vcObjects"] = vc
    if extra:
        sv.update(extra)
    pos = {"x": x, "y": y, "z": next(n) * 100, "width": w, "height": h, "tabOrder": next(n)}
    return {
        "x": x,
        "y": y,
        "z": pos["z"],
        "width": w,
        "height": h,
        "config": json.dumps({"name": nm, "layouts": [{"id": 0, "position": pos}], "singleVisual": sv}),
        "filters": json.dumps(list(filters)),
        "tabOrder": pos["tabOrder"],
        "_n": nm,
    }


def text(x, y, w, h, paras, box=False):
    P = []
    if box:
        paras = [
            q
            for p in paras
            for q in (
                (p, [("", 5)])
                if isinstance(p, list) and p[0][0] and not (len(p[0]) > 2 and p[0][1] == 15)
                else (p,)
            )
        ]
    for p in paras:
        runs = []
        for r in p if isinstance(p, list) else [p]:
            v, size, bold, color = (list(r) + [None] * 4)[:4]
            url = r[4] if len(r) > 4 else None
            runs.append(
                {
                    "value": v,
                    "textStyle": {
                        "fontFamily": "Segoe UI",
                        "fontSize": f"{size or 11}pt",
                        "color": color or INK,
                        **({"fontWeight": "bold"} if bold else {}),
                    },
                    **({"url": url} if url else {}),
                }
            )
        P.append({"textRuns": runs})
    return vis("textbox", x, y, w, h, objects={"general": [{"properties": {"paragraphs": P}}]}, box=box)


def head(t, sub, w=800):
    return text(24, 14, w, 70, [[(t, 22, True)], [(sub, 11, False, MID_)]])


YEAR = c("Year", "Year")


def yearslicer(x, y, w, years, default=2025, h=54):
    sel = {
        "filter": {
            "filter": {
                "Version": 2,
                "From": [{"Name": "y", "Entity": "Year", "Type": 0}],
                "Where": [
                    {
                        "Condition": {
                            "In": {
                                "Expressions": [YEAR.col({"Source": "y"})],
                                "Values": [[{"Literal": {"Value": f"{default}D"}}]],
                            }
                        }
                    }
                ],
            }
        }
    }
    return vis(
        "slicer",
        x,
        y,
        w,
        h,
        {"Values": [YEAR]},
        {
            "data": [{"properties": {"mode": S("Basic")}}],
            "general": [{"properties": {"orientation": lit("1D"), **sel}}],
            "selection": [{"properties": {"singleSelect": B(True), "strictSingleSelect": B(True)}}],
            "header": [{"properties": {"show": B(False)}}],
            "items": [{"properties": {"textSize": D(11), "fontColor": COL(INK)}}],
        },
        filters=[infilter(YEAR, [f"{v}D" for v in years])],
    )


def dropdown(x, y, w, f, title, filters=()):
    return vis(
        "slicer",
        x,
        y,
        w,
        66,
        {"Values": [f]},
        {
            "data": [{"properties": {"mode": S("Dropdown")}}],
            "header": [
                {"properties": {"show": B(True), "text": S(title), "fontColor": COL(MID_), "textSize": D(10)}}
            ],
        },
        filters=filters,
    )


def card(x, y, w, h, f, label, hot=False):
    return vis(
        "card",
        x,
        y,
        w,
        h,
        {"Values": [f]},
        {
            "labels": [
                {
                    "properties": {
                        "fontSize": D(26),
                        "color": COL(INK),
                        "fontFamily": FONT,
                        "labelDisplayUnits": D(1),
                    }
                }
            ],
            "categoryLabels": [{"properties": {"show": B(False)}}],
        },
        title=label,
    )


fill = lambda ref, col: {"properties": {"fill": COL(col)}, "selector": {"metadata": ref}}
AX = lambda **k: [
    {
        "properties": {
            "labelColor": COL(MID_),
            "fontSize": D(10),
            "showAxisTitle": B(False),
            "gridlineColor": COL("#E8E5DB"),
            **k,
        }
    }
]
LEG = [
    {
        "properties": {
            "show": B(True),
            "position": S("Top"),
            "showTitle": B(False),
            "labelColor": COL(MID_),
            "fontSize": D(10),
        }
    }
]
rep, ass, non = (
    m("Emissions reported Mt", "Share reported"),
    m("Emissions assumed Mt", "Share assumed"),
    m("Emissions not listed Mt", "Not listed, or unknown"),
)
CO, LG, FY, CM, PS, PH = (
    "V_COMPANY",
    "V_COMPANY_LEAGUE",
    "V_FACILITY_YEAR",
    "V_CARBON_VS_MARKET",
    "V_PORTFOLIO_SECTOR",
    "V_PORTFOLIO_HOLDING",
)
comp = c(CO, "COMPANY_NAME", name="Company")
sec = c(CO, "SECTOR_NAME", name="Sector")
listed = infilter(c(CO, "IS_LISTED"), ["true"])
Y5 = range(2021, 2026)
pages = []
# 1 Overview
ys = yearslicer(836, 20, 420, range(2021, 2027))
cols = [fill(rep.ref(), HOT), fill(ass.ref(), LIGHT), fill(non.ref(), GREY)]
trend = vis(
    "columnChart",
    24,
    210,
    610,
    196,
    {"Category": [c("V_MONTH", "MONTH_START", name="Month")], "Y": [rep, ass, non]},
    {"dataPoint": cols, "categoryAxis": AX(axisType=S("Scalar")), "valueAxis": AX(), "legend": LEG},
    title="Million tonnes per month, 2021 to June 2026",
)
src = c("V_EMISSIONS_MONTHLY", "SOURCE_GROUP", name="Source")
bars = vis(
    "barChart",
    24,
    418,
    610,
    278,
    {"Category": [src], "Y": [rep, ass, non], "Tooltips": [m("Emissions Mt", "Total")]},
    {
        "dataPoint": cols,
        "categoryAxis": AX(maxMarginFactor=D(45), preferredCategoryWidth=D(18), innerPadding=D(25)),
        "valueAxis": AX(),
        "legend": [{"properties": {"show": B(False)}}],
    },
    title="Million tonnes by kind of source, in the chosen year",
    order=(m("Emissions Mt"), 2),
)
kind = c(FY, "OWNER_KIND", name="Largest owner")
mp = vis(
    "scatterChart",
    646,
    210,
    610,
    486,
    {
        "Category": [c(FY, "PLANT", name="Plant")],
        "Series": [kind],
        "X": [c(FY, "LONGITUDE", agg=1, name="Longitude")],
        "Y": [c(FY, "LATITUDE", agg=1, name="Latitude")],
        "Size": [c(FY, "EMISSIONS_TCO2E", agg=0, name="Tonnes")],
        "Tooltips": [
            c(FY, "LARGEST_OWNER", agg=3, name="Owner"),
            c(FY, "SOURCE_GROUP", agg=3, name="Source"),
        ],
    },
    {
        "categoryAxis": [
            {
                "properties": {
                    "show": B(False),
                    "start": D(-126),
                    "end": D(-66),
                    "showAxisTitle": B(False),
                    "gridlineShow": B(False),
                }
            }
        ],
        "valueAxis": [
            {
                "properties": {
                    "show": B(False),
                    "start": D(24),
                    "end": D(50),
                    "showAxisTitle": B(False),
                    "gridlineShow": B(False),
                }
            }
        ],
        "legend": LEG,
        "bubbles": [{"properties": {"bubbleSize": D(-10)}}],
        "fillPoint": [{"properties": {"show": B(True)}}],
        "dataPoint": [
            {
                "properties": {"fill": COL(v)},
                "selector": {
                    "data": [
                        {
                            "scopeId": {
                                "Comparison": {
                                    "ComparisonKind": 0,
                                    "Left": kind.col({"Entity": FY}),
                                    "Right": {"Literal": {"Value": f"'{t}'"}},
                                }
                            }
                        }
                    ]
                },
            }
            for t, v in (("Listed company", HOT), ("Not listed, or unknown", "#8B877C"))
        ],
    },
    title="The 800 largest plants, placed by longitude and latitude",
    filters=[
        topn(c(FY, "PLANT"), c(FY, "EMISSIONS_TCO2E", agg=0), 800),
        infilter(c(FY, "IS_FACILITY"), ["true"]),
    ],
)
w = 298
pages.append(
    (
        "Overview",
        [
            head(
                "Who owns this carbon?",
                "Greenhouse gas emissions of US plants, and the listed companies that own them",
            ),
            ys,
            card(24, 96, w, 102, m("Emissions Mt"), "Million tonnes of CO2 equivalent"),
            card(24 + w + 13, 96, w, 102, m("Emissions change"), "Change to the year before"),
            card(24 + 2 * (w + 13), 96, w, 102, m("Listed share"), "Share of listed companies"),
            card(24 + 3 * (w + 13), 96, w, 102, m("Assumed share"), "Of that, rests on assumed shares"),
            trend,
            bars,
            mp,
        ],
        [(ys["_n"], trend["_n"], 3)],
    )
)
# 2 League table
top = vis(
    "barChart",
    24,
    166,
    440,
    530,
    {"Category": [comp], "Y": [rep, ass], "Tooltips": [m("Emissions Mt", "Total")]},
    {
        "dataPoint": cols[:2],
        "categoryAxis": AX(maxMarginFactor=D(45), preferredCategoryWidth=D(18), innerPadding=D(25)),
        "valueAxis": AX(),
        "legend": LEG,
    },
    title="The 15 largest owners, million tonnes",
    filters=[listed, topn(c(CO, "COMPANY_NAME"), m("Emissions Mt"), 15)],
    order=(m("Emissions Mt"), 2),
)
tab = vis(
    "tableEx",
    476,
    166,
    780,
    530,
    {
        "Values": [
            comp,
            m("Emissions Mt", "Mt"),
            m("Assumed share", "Assumed"),
            m("Emissions change", "Change"),
            m("Carbon intensity", "Intensity"),
            m("Company note", "What to know"),
        ]
    },
    {
        "columnWidth": [
            {"properties": {"value": D(v)}, "selector": {"metadata": k}}
            for k, v in (
                (comp.ref(), 186),
                (K + ".Emissions Mt", 50),
                (K + ".Assumed share", 74),
                (K + ".Emissions change", 62),
                (K + ".Carbon intensity", 68),
                (K + ".Company note", 300),
            )
        ],
        "grid": [
            {
                "properties": {
                    "autoSizeColumnWidth": B(False),
                    "textSize": D(9),
                    "gridHorizontalColor": COL("#E8E5DB"),
                    "rowPadding": D(3),
                }
            }
        ],
        "columnHeaders": [
            {
                "properties": {
                    "fontColor": COL(INK),
                    "bold": B(True),
                    "backColor": COL(CARD),
                    "fontSize": D(10),
                }
            }
        ],
        "total": [{"properties": {"totals": B(False)}}],
        "values": [
            {
                "properties": {
                    "backColorPrimary": COL(CARD),
                    "backColorSecondary": COL("#FBFAF6"),
                    "fontColorPrimary": COL(INK),
                    "fontColorSecondary": COL(INK),
                    "wordWrap": B(False),
                }
            }
        ],
    },
    title="All companies. Intensity is in tonnes per million USD of revenue",
    filters=[listed],
    order=(m("Emissions Mt", "Mt"), 2),
)
pages.append(
    (
        "League table",
        [
            head(
                "Who emits the most, and how much per dollar",
                "Emissions by the owner of today. Intensity uses the plants a company owned in that year",
            ),
            yearslicer(24, 88, 440, Y5, h=66),
            dropdown(476, 88, 300, sec, "Sector", [listed]),
            dropdown(788, 88, 300, comp, "Company", [listed]),
            top,
            tab,
        ],
        [],
    )
)
# 3 Market
fit = c(CO, "SCOPE_FIT", name="Fit")
core = infilter(fit, ["'core'", "'partial'"])


def sc(y, mm, title, h):
    return vis(
        "scatterChart",
        24,
        y,
        820,
        h,
        {
            "Category": [comp],
            "Series": [fit],
            "X": [m("Carbon intensity", "Intensity")],
            "Y": [mm],
            "Tooltips": [m("Company note", "What to know")],
        },
        {
            "categoryAxis": AX(
                axisScale=S("log"),
                logAxisScale=B(True),
                start=D(0.03),
                end=D(30000),
                showAxisTitle=B(True),
                titleText=S("Tonnes per million USD of revenue, on a logarithmic scale"),
                titleColor=COL(MID_),
            ),
            "valueAxis": AX(),
            "legend": LEG,
            "bubbles": [{"properties": {"bubbleSize": D(0)}}],
            "dataPoint": [
                {
                    "properties": {"fill": COL(v)},
                    "selector": {
                        "data": [
                            {
                                "scopeId": {
                                    "Comparison": {
                                        "ComparisonKind": 0,
                                        "Left": fit.col({"Entity": CO}),
                                        "Right": {"Literal": {"Value": f"'{t}'"}},
                                    }
                                }
                            }
                        ]
                    },
                }
                for t, v in (("core", HOT), ("partial", "#8B877C"))
            ],
        },
        title=title,
        filters=[listed, core],
    )


pages.append(
    (
        "Carbon and share prices",
        [
            head(
                "Does the market care?",
                "Carbon intensity of one year against the share price of the year after",
            ),
            yearslicer(24, 88, 440, Y5, h=66),
            dropdown(476, 88, 300, sec, "Sector", [listed]),
            sc(
                166,
                m("Next year return", "Return in the next year"),
                "Share return in the year after the emissions",
                259,
            ),
            sc(
                437,
                m("Next year volatility", "Volatility in the next year"),
                "Volatility in the year after the emissions",
                259,
            ),
            text(
                856,
                166,
                400,
                530,
                [
                    [("What I see", 15, True)],
                    [
                        (
                            "I see no clear link. Over five years, companies with a high intensity did 2.1 percentage points better than the median of their sector, the middle 1.4 points worse, and those with a low intensity 0.3 points better. That is small next to the usual ups and downs of a share.",
                            12,
                        )
                    ],
                    [("", 6)],
                    [("How to read it", 15, True)],
                    [("Each dot is a company. Further right means more emissions for each dollar.", 12)],
                    [("Core: its plants are its main source of emissions.", 12)],
                    [
                        (
                            "Partial: a large part of its own emissions is not in the data, so its value is too low.",
                            12,
                        )
                    ],
                    [("Plants are in the USA and revenue is worldwide.", 12)],
                    [("", 6)],
                    [
                        (
                            "This describes the past. It shows no cause, and it is no forecast and no investment advice.",
                            12,
                            True,
                        )
                    ],
                ],
                True,
            ),
        ],
        [],
    )
)
# 4 Portfolio
pn = c(PS, "PORTFOLIO_NAME", name="Portfolio")
bench = "'Synthetic multi-sector benchmark'"
ps = c(PS, "SECTOR_NAME", name="Sector")
pi, bi = (
    m("Portfolio intensity", "Sample utilities portfolio"),
    m("Benchmark intensity", "Synthetic multi-sector benchmark"),
)
mo, ca = m("Share of money"), m("Share of carbon")
py = yearslicer(900, 20, 356, Y5)
line = vis(
    "lineChart",
    24,
    210,
    610,
    230,
    {"Category": [YEAR], "Y": [pi, bi]},
    {
        "dataPoint": [fill(pi.ref(), HOT), fill(bi.ref(), INK)],
        "categoryAxis": AX(axisType=S("Categorical")),
        "valueAxis": AX(start=D(0)),
        "legend": LEG,
        "lineStyles": [{"properties": {"showMarker": B(True), "strokeWidth": D(3)}}],
    },
    title="Carbon intensity, tonnes per million USD of revenue",
    filters=[infilter(YEAR, [f"{v}D" for v in Y5])],
)
hold = c(PH, "COMPANY_NAME", name="Company")
w = 402
pages.append(
    (
        "Portfolio",
        [
            head(
                "A portfolio of utilities against a synthetic benchmark",
                "Same weight for every company, same year and same method on both sides",
            ),
            py,
            card(24, 96, w, 102, m("Portfolio intensity"), "Portfolio carbon intensity (40 utilities)"),
            card(
                24 + w + 13, 96, w, 102, m("Benchmark intensity"), "Benchmark carbon intensity (87 companies)"
            ),
            card(24 + 2 * (w + 13), 96, w, 102, m("Difference to benchmark"), "Percentage difference"),
            line,
            vis(
                "clusteredBarChart",
                646,
                210,
                610,
                230,
                {"Category": [ps], "Y": [mo, ca]},
                {
                    "dataPoint": [fill(mo.ref(), GREY), fill(ca.ref(), INK)],
                    "categoryAxis": AX(
                        maxMarginFactor=D(45), preferredCategoryWidth=D(18), innerPadding=D(25)
                    ),
                    "valueAxis": AX(show=B(False), gridlineShow=B(False)),
                    "legend": LEG,
                    "labels": [
                        {
                            "properties": {
                                "show": B(True),
                                "fontSize": D(9),
                                "color": COL(INK),
                                "fontFamily": S("Segoe UI"),
                            }
                        }
                    ],
                },
                title="Sectors of the synthetic multi-sector benchmark",
                order=(ca, 2),
                filters=[infilter(pn, [bench])],
            ),
            vis(
                "barChart",
                24,
                452,
                610,
                244,
                {"Category": [hold], "Y": [m("Holding share of carbon", "Share of the carbon intensity")]},
                {
                    "dataPoint": [{"properties": {"fill": COL(HOT)}}],
                    "categoryAxis": AX(
                        maxMarginFactor=D(45), preferredCategoryWidth=D(18), innerPadding=D(25)
                    ),
                    "valueAxis": AX(show=B(False), gridlineShow=B(False)),
                    "labels": [
                        {
                            "properties": {
                                "show": B(True),
                                "fontSize": D(9),
                                "color": COL(INK),
                                "fontFamily": S("Segoe UI"),
                            }
                        }
                    ],
                },
                title="The 8 companies that add most to the utilities portfolio",
                filters=[
                    infilter(c(PH, "PORTFOLIO_NAME"), ["'Sample utilities portfolio'"]),
                    topn(c(PH, "COMPANY_NAME"), c(PH, "CONTRIBUTION", agg=0), 8),
                ],
                order=(m("Holding share of carbon"), 2),
            ),
            text(
                646,
                452,
                610,
                244,
                [
                    [("What to know", 15, True)],
                    [
                        (
                            "The benchmark is a simulated portfolio of 87 companies across carbon-intensive sectors. It does not represent a real market index or the broader investment market.",
                            11,
                        )
                    ],
                    [
                        (
                            "All 40 utilities are also in the benchmark, and that makes the difference look smaller than it is. Each has the same weight, so a small company can add a lot.",
                            11,
                        )
                    ],
                    [
                        (
                            "Plants are in the USA and revenue is worldwide. Companies without a value are left out, and their weight is spread over the others.",
                            11,
                        )
                    ],
                ],
                True,
            ),
        ],
        [(py["_n"], line["_n"], 3)],
    )
)
# 5 Notes
site = "https://carbon.iahsanmustafa.com"
repo = "https://github.com/Ahsan221B/Carbon-vs-Capital"
pages.append(
    (
        "Notes",
        [
            head(
                "Where the numbers come from, and what they cannot tell you",
                "Emissions are independent estimates and not what companies say about themselves",
                1232,
            ),
            vis(
                "card",
                24,
                96,
                1232,
                70,
                {"Values": [m("Data status")]},
                {
                    "labels": [{"properties": {"fontSize": D(15), "color": COL(INK), "fontFamily": FONT}}],
                    "categoryLabels": [{"properties": {"show": B(False)}}],
                },
            ),
            text(
                24,
                178,
                610,
                500,
                [
                    [("Limits", 15, True)],
                    [
                        (
                            "The plants are all in the USA and the revenue is worldwide. A company with plants abroad looks cleaner than it is.",
                            13,
                        )
                    ],
                    [
                        (
                            "Oil and gas production and transport have no owners in the source. Over the whole period 35.4% of the emissions belong to a listed company. Without these two parts it is 49.5%.",
                            13,
                        )
                    ],
                    [
                        (
                            "About a quarter of the emissions of listed companies rests on ownership shares that I had to assume. They have a lighter colour.",
                            13,
                        )
                    ],
                    [
                        (
                            "The source names one owner per plant and no dates. I corrected eight large deals by hand, and smaller ones are missing.",
                            13,
                        )
                    ],
                    [
                        (
                            "Revenue moves with prices. An intensity can fall without any change at the plants.",
                            13,
                        )
                    ],
                    [
                        (
                            "No intensity: the main business of the company is something else, or its revenue is missing.",
                            13,
                        )
                    ],
                ],
                True,
            ),
            text(
                646,
                178,
                610,
                500,
                [
                    [("Words", 15, True)],
                    [("Mt: million tonnes of CO2 equivalent over 100 years.", 13)],
                    [("Carbon intensity: tonnes per million USD of revenue.", 13)],
                    [("Assumed share: the source names an owner without the percentage.", 13)],
                    [("", 6)],
                    [("Sources", 15, True)],
                    [
                        (
                            "Emissions: Climate TRACE, CC BY 4.0. Financials: SEC EDGAR. Identifiers: GLEIF and OpenFIGI. Returns are my own calculation from daily prices.",
                            13,
                        )
                    ],
                    [("", 6)],
                    [("More", 15, True)],
                    [("Interactive website: ", 13), ("carbon.iahsanmustafa.com", 13, True, "#B8430A", site)],
                    [("Code, decisions and tests: ", 13), ("GitHub", 13, True, "#B8430A", repo)],
                    [
                        (
                            "Built by Ahsan Mustafa with Azure Data Factory, Databricks, Snowflake and Power BI.",
                            13,
                        )
                    ],
                ],
                True,
            ),
        ],
        [],
    )
)
secs = []
for i, (t, v, rel) in enumerate(pages):
    for q in v:
        q.pop("_n")
    cfg = {
        "objects": {
            "background": [{"properties": {"color": COL(BG), "transparency": D(0)}}],
            "outspace": [{"properties": {"color": COL(BG), "transparency": D(0)}}],
        }
    }
    if rel:
        cfg["relationships"] = [{"source": a, "target": b, "type": k} for a, b, k in rel]
    secs.append(
        {
            "id": i,
            "name": f"ReportSection{i + 1:02d}carbon",
            "displayName": t,
            "filters": "[]",
            "ordinal": i,
            "visualContainers": v,
            "config": json.dumps(cfg),
            "displayOption": 1,
            "width": 1280,
            "height": 720,
        }
    )
theme = {
    "name": "Carbon vs Capital",
    "dataColors": [HOT, INK, "#8B877C", LIGHT, GREY, "#B8430A", "#67655F", "#D2CFC6"],
    "background": BG,
    "foreground": INK,
    "tableAccent": HOT,
}
layout = {
    "id": 0,
    "resourcePackages": [
        {
            "resourcePackage": {
                "name": "RegisteredResources",
                "type": 1,
                "items": [{"type": 202, "path": "carbon.json", "name": "carbon.json"}],
                "disabled": False,
            }
        }
    ],
    "sections": secs,
    "config": json.dumps(
        {
            "version": "5.59",
            "themeCollection": {"customTheme": {"name": "carbon.json", "version": "5.59", "type": 1}},
            "activeSectionIndex": 0,
            "defaultDrillFilterOtherVisuals": True,
            "settings": {
                "useNewFilterPaneExperience": True,
                "allowChangeFilterTypes": True,
                "useStylableVisualContainerHeader": True,
                "exportDataMode": 1,
            },
            "objects": {
                "section": [{"properties": {"verticalAlignment": S("Top")}}],
                "outspacePane": [{"properties": {"expanded": B(False), "visible": B(False)}}],
            },
        }
    ),
    "layoutOptimization": 0,
    "filters": "[]",
}
con = {
    "Version": 3,
    "Connections": [
        {
            "Name": "EntityDataSource",
            "ConnectionString": f'Data Source=pbiazure://api.powerbi.com;Initial Catalog={DS};Identity Provider="https://login.microsoftonline.com/common, https://analysis.windows.net/powerbi/api, 7f67af8a-fedc-4b08-8b4e-37c4d127b6cf";Integrated Security=ClaimsToken',
            "ConnectionType": "pbiServiceLive",
            "PbiServiceModelId": MID,
            "PbiModelVirtualServerName": "sobe_wowvirtualserver",
            "PbiModelDatabaseName": DS,
        }
    ],
}
ct = (
    '<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="json" ContentType="" />'
    + "".join(
        f'<Override PartName="/{p}" ContentType="{t}" />'
        for p, t in (
            ("Version", ""),
            ("Connections", ""),
            ("Report/Layout", ""),
            ("Settings", "application/json"),
            ("Metadata", "application/json"),
        )
    )
    + "</Types>"
)
u = lambda s: s.encode("utf-16-le")


def write(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Version", u("1.28"))
        z.writestr("[Content_Types].xml", "\ufeff" + ct)
        z.writestr("Report/Layout", u(json.dumps(layout, ensure_ascii=False)))
        z.writestr(
            "Settings",
            u(
                '{"Version":4,"ReportSettings":{},"QueriesSettings":{"TypeDetectionEnabled":true,"RelationshipImportEnabled":true,"Version":"2.128.0.0"}}'
            ),
        )
        z.writestr(
            "Metadata",
            u(
                '{"Version":5,"AutoCreatedRelationships":[],"CreatedFrom":"Cloud","CreatedFromRelease":"2024.11"}'
            ),
        )
        z.writestr("Connections", json.dumps(con))
        z.writestr("Report/StaticResources/RegisteredResources/carbon.json", json.dumps(theme))


if OUT:
    write(OUT)
    print("elements on the pages:", sum(len(p["visualContainers"]) for p in secs))
