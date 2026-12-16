"""District-level Student Learning Survey key results (the open file has no school level)."""
import pandas as pd, json
d=pd.read_csv("raw/sls/sls_2021_25.csv.gz",encoding="cp1252",low_memory=False)
d=d[(d.SUB_POPULATION=="All Students")&(d.PUBLIC_OR_INDEPENDENT.fillna("").str.contains("Public|Province",regex=True)|(d.DATA_LEVEL=="District Level"))]
Q={"safe":"Q22","belong":"S81","care":"Q26A"}
yrs=sorted(d.SCHOOL_YEAR.unique())[-2:]          # pool last two years for stability
d=d[d.SCHOOL_YEAR.isin(yrs)&d.QUESTION_ID.isin(Q.values())]
for c in ["POSITIVE_CNT","NEUTRAL_CNT","NEGATIVE_CNT"]: d[c]=pd.to_numeric(d[c],errors="coerce")
d["band"]=d.GRADE.map({4:"elem",7:"elem",10:"sec",11:"sec",12:"sec"})
d["key"]=d.DISTRICT_NUMBER.fillna(0).astype(int)
g=d.groupby(["key","band","QUESTION_ID"])[["POSITIVE_CNT","NEUTRAL_CNT","NEGATIVE_CNT"]].sum()
g["pct"]=(100*g.POSITIVE_CNT/g.sum(axis=1)).round(0)
out={}
g=g.dropna(subset=["pct"])
for (k,band,q),r in g.iterrows():
    out.setdefault(str(k),{}).setdefault(band,{})[{v:kk for kk,v in Q.items()}[q]]=int(r.pct)
out["years"]=yrs
json.dump(out,open("sls_key.json","w"))
for k in ["0"]+[str(i) for i in range(35,46)]: print(k,out.get(k))
