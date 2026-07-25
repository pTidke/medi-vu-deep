import pandas as pd
c = pd.read_parquet('data/gold/zcta_composite.parquet')
u = pd.read_parquet('data/gold/zcta_composite_uncertainty_full.parquet')
m = c.merge(u, on='geo_id')

print("rank_equal range:", c.rank_equal.min(), "-", c.rank_equal.max(), "n =", len(c))
print("duplicated ranks:", int(c.rank_equal.duplicated().sum()))
print("\nrank 1 (should be the WORST):")
print(c.nsmallest(3,'rank_equal')[['geo_id','score_equal','rank_equal']].to_string(index=False))
print("\nhighest score (should also be rank 1):")
print(c.nlargest(3,'score_equal')[['geo_id','score_equal','rank_equal']].to_string(index=False))
print("\npoint rank vs MC median, Spearman:")
from scipy.stats import spearmanr
ok = m[['rank_equal','rank_median']].dropna()
print(round(spearmanr(ok.rank_equal, ok.rank_median)[0], 4), "on", len(ok))
print("\nbiggest point-vs-MC disagreements:")
m['d'] = (m.rank_equal - m.rank_median).abs()
print(m.nlargest(5,'d')[['geo_id','rank_equal','rank_median','rank_p05','rank_p95','population']].to_string(index=False))