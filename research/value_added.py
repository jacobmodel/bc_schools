"""Value-added proxy: cohort growth G4 (year t) -> G7 (year t+3) at the same school.
Open data is school aggregates only, so this is a cohort (not student-linked) estimate.
Method: per skill, z = (school avg - province avg)/province SD (student-level units).
Predict G7 z from same cohort's G4 z (pooled OLS, all BC public schools) -> residual = growth.
Average residuals over cohorts x skills, weighted by writers; shrink toward 0 (empirical Bayes)."""
import pandas as pd, numpy as np
A=pd.read_csv("raw/fsa_2017_21_csv/fsa_2017-18_to_2020-21.csv",encoding="cp1252",low_memory=False)
B=pd.read_csv("raw/fsa_2021_26_csv/fsa_2021-22_to_2025-26.csv",encoding="cp1252",low_memory=False)
d=pd.concat([A,B]); d=d[d.SUB_POPULATION=="All Students"]
d["skill"]=d.FSA_SKILL_CODE.replace({"Reading":"Literacy"})
d=d[d.skill.isin(["Literacy","Numeracy"])]
d["y"]=d.SCHOOL_YEAR.str[:4].astype(int)
for c in ["AVG_SCORE","STDEV_SCORE","NUMBER_WRITERS"]: d[c]=pd.to_numeric(d[c],errors="coerce")
P=d[d.DATA_LEVEL=="Province Level"].groupby(["y","GRADE","skill"])[["AVG_SCORE","STDEV_SCORE"]].first()
S=d[(d.DATA_LEVEL=="School Level")&(d.PUBLIC_OR_INDEPENDENT!="Independent School")].dropna(subset=["AVG_SCORE"]).copy()
S=S.join(P,on=["y","GRADE","skill"],rsuffix="_p")
S["z"]=(S.AVG_SCORE-S.AVG_SCORE_p)/S.STDEV_SCORE_p
S["mincode"]=S.SCHOOL_NUMBER.astype(str).str.replace(r"\.0$","",regex=True).str.zfill(8)
g4=S[S.GRADE==4][["mincode","SCHOOL_NAME","y","skill","z","NUMBER_WRITERS"]]
g7=S[S.GRADE==7][["mincode","y","skill","z","NUMBER_WRITERS"]]; g7=g7.assign(y=g7.y-3)
C=g4.merge(g7,on=["mincode","y","skill"],suffixes=("4","7"))
C=C[(C.NUMBER_WRITERS4>=8)&(C.NUMBER_WRITERS7>=8)]

# cohort size change G4 -> G7 (expected writers): a proxy for students joining/leaving between the tests
S["E"]=pd.to_numeric(S.NUMBER_EXPECTED_WRITERS,errors="coerce")
_e=S.groupby(["mincode","GRADE","y"]).E.max().unstack(1).reset_index()
_a=_e[["mincode","y",4]].dropna(); _b=_e[["mincode","y",7]].dropna().assign(y=lambda d:d.y-3)
_K=_a.merge(_b,on=["mincode","y"]); _K=_K[_K[4]>=10]
LSZ=np.log(_K[7]/_K[4]).groupby(_K.mincode).mean()
CHOICE=r"Fundamental|Fine Arts|Traditional|Montessori|Academy|School of the Arts|Program|Mini"

def est(C):
    """School-level: mean G7 z vs mean G4 z of the SAME cohorts; slope corrected for noise in G4 (errors-in-variables),
    then controlling for cohort-size change (students moving in/out between Grade 4 and 7)."""
    G=C.groupby("mincode").apply(lambda g: pd.Series({"name":g.SCHOOL_NAME.iloc[0],
        "z4":np.average(g.z4,weights=g.NUMBER_WRITERS4),"z7":np.average(g.z7,weights=g.NUMBER_WRITERS7),
        "n4":g.NUMBER_WRITERS4.sum()/2,"n7":g.NUMBER_WRITERS7.sum()/2,"cohorts":g.y.nunique(),
        "cv":np.var(g.z7-g.z4,ddof=1) if len(g)>2 else np.nan}),include_groups=False)
    G["lsz"]=LSZ.reindex(G.index).fillna(0)
    b0=np.polyfit(G.z4,G.z7,1)[0]; lam=1-np.mean(1/G.n4)/G.z4.var(); b=b0/lam
    y=G.z7-b*G.z4; c=np.polyfit(G.lsz,y,1)[0]
    G["raw"]=y-y.mean()-c*(G.lsz-G.lsz.mean()); G.attrs["c"]=c; return G,b0,lam,b
G,b0,lam,b=est(C)
C["h"]=C.y%2; r=est(C[C.h==0])[0].raw.corr(est(C[C.h==1])[0].raw); rel=2*r/(1+r)
# empirical-Bayes shrinkage: noise_i = within-school cohort variance / #cohort-skills; between = rel*var
k=C.groupby("mincode").size().reindex(G.index); noise=np.nanmean(G.cv)/k
between=G.raw.var()-noise.mean(); G["shrink"]=between/(between+noise); G["growth"]=(G.raw*G.shrink)
G["growth_pct"]=(G.growth.rank(pct=True)*100).round(1)
G["size_change"]=(np.exp(G.lsz)-1).round(3)
G["flag"]=np.where(G.name.str.contains(CHOICE,case=False),"choice",np.where(G.size_change.abs()>.25,"churn",""))
print(f"cohort-size coefficient {G.attrs['c']:.3f} z per log-unit; flagged {dict(G.flag.value_counts())}")
print(f"slope {b0:.2f} -> {b:.2f} (G4 reliability {lam:.2f}); schools {len(G)}; split-half r {r:.2f} -> reliability {rel:.2f}; between SD {between**.5:.3f} z")
G[["name","cohorts","n7","z4","z7","size_change","raw","shrink","growth","growth_pct","flag"]].round(4).to_csv("school_growth.csv")
