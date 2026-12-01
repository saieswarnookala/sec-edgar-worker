# Fetch SEC "Insider Transactions Data Sets" (Forms 3/4/5, quarterly since 2006q1) and keep only open-market purchases
# (non-derivative, TRANS_CODE 'P'). Output: data/insider_purchases.csv.gz (one row per purchase line).
#   QUARTERS=2024q1 python scripts/fetch_insider.py     -> one quarter (dry run)
#   QUARTERS=all    python scripts/fetch_insider.py     -> 2006q1 .. last published quarter
import os, io, sys, time, zipfile, datetime as dt, urllib.request
import pandas as pd

UA = os.environ.get("SEC_USER_AGENT") or "Sentinel research contact@example.com"
BASE = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/{q}_form345.zip"
OUT = os.environ.get("OUT", "data/insider_purchases.csv.gz")

def quarters():
    q = os.environ.get("QUARTERS", "2024q1")
    if q != "all": return q.split(",")
    t = dt.date.today(); out = []
    for y in range(2006, t.year + 1):
        for k in range(1, 5):
            if (y, k) < (t.year, (t.month - 1) // 3 + 1): out.append(f"{y}q{k}")
    return out

def get(url, tries=6):
    for i in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}), timeout=180)
            return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            print("  retry", i + 1, e.code, flush=True)
        except Exception as e:
            print("  retry", i + 1, str(e)[:80], flush=True)
        time.sleep(5 * (i + 1))
    return None

def read(z, name, cols):
    n = [x for x in z.namelist() if x.upper().endswith(name)]
    if not n: raise RuntimeError(f"{name} missing; files: {z.namelist()}")
    return pd.read_csv(z.open(n[0]), sep="\t", dtype=str, usecols=lambda c: c in cols, quoting=3, on_bad_lines="skip", encoding_errors="replace")

def one(q):
    raw = get(BASE.format(q=q))
    if raw is None: print(q, "not found", flush=True); return None
    z = zipfile.ZipFile(io.BytesIO(raw))
    tr = read(z, "NONDERIV_TRANS.TSV", {"ACCESSION_NUMBER", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES", "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD", "EQUITY_SWAP_INVOLVED"})
    tr = tr[(tr.TRANS_CODE == "P") & (tr.TRANS_ACQUIRED_DISP_CD.fillna("A") == "A")]
    sub = read(z, "SUBMISSION.TSV", {"ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERTRADINGSYMBOL"})
    own = read(z, "REPORTINGOWNER.TSV", {"ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP", "RPTOWNER_TITLE"})
    # one row per filing: first owner CIK, all roles OR'ed (joint filings by related entities count once)
    own["rel"] = own.RPTOWNER_RELATIONSHIP.fillna("").str.lower()
    g = own.groupby("ACCESSION_NUMBER")
    o = pd.DataFrame({"owner_cik": g.RPTOWNERCIK.first(), "n_owners": g.size(),
                      "is_dir": g.rel.apply(lambda s: s.str.contains("director").any()).astype(int),
                      "is_off": g.rel.apply(lambda s: s.str.contains("officer").any()).astype(int),
                      "is_ten": g.rel.apply(lambda s: s.str.contains("tenpercent|10%|ten percent").any()).astype(int),
                      "title": g.RPTOWNER_TITLE.apply(lambda s: "|".join(sorted(set(x for x in s.dropna().astype(str))))[:80])})
    d = tr.merge(sub, on="ACCESSION_NUMBER").merge(o, left_on="ACCESSION_NUMBER", right_index=True, how="left")
    d = d[d.DOCUMENT_TYPE.fillna("").str.match(r"^(4|4/A|5|5/A)$")]
    d["shares"] = pd.to_numeric(d.TRANS_SHARES, errors="coerce"); d["price"] = pd.to_numeric(d.TRANS_PRICEPERSHARE, errors="coerce")
    d["value"] = (d.shares * d.price).round(0)
    for c, src in (("filing_date", "FILING_DATE"), ("trans_date", "TRANS_DATE")):
        d[c] = pd.to_datetime(d[src], format="%d-%b-%Y", errors="coerce").dt.strftime("%Y-%m-%d")
    out = pd.DataFrame({"issuer_cik": d.ISSUERCIK, "ticker": d.ISSUERTRADINGSYMBOL.fillna("").str.upper().str.strip(), "filing_date": d.filing_date,
                        "trans_date": d.trans_date, "owner_cik": d.owner_cik, "n_owners": d.n_owners, "is_dir": d.is_dir, "is_off": d.is_off,
                        "is_ten": d.is_ten, "title": d.title, "shares": d.shares, "price": d.price, "value": d.value,
                        "swap": d.EQUITY_SWAP_INVOLVED.fillna("0"), "acc": d.ACCESSION_NUMBER})
    out = out.dropna(subset=["filing_date"])
    print(q, f"{len(raw)/1e6:.0f} MB zip -> {len(out)} purchase lines, {out.issuer_cik.nunique()} issuers, $ {out.value.sum()/1e9:.1f}B", flush=True)
    return out

def main():
    parts = []
    for q in quarters():
        try:
            x = one(q)
            if x is not None: parts.append(x)
        except Exception as e:
            print(q, "FAILED:", str(e)[:200], flush=True)
        time.sleep(0.5)
    if not parts: sys.exit("no data")
    df = pd.concat(parts, ignore_index=True).sort_values(["filing_date", "issuer_cik"])
    df.to_csv(OUT, index=False, compression="gzip")
    print("wrote", OUT, len(df), "rows", f"{os.path.getsize(OUT)/1e6:.1f} MB", df.filing_date.min(), "->", df.filing_date.max(), flush=True)

if __name__ == "__main__":
    main()
