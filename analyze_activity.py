"""Сопоставление первой наблюдаемой активности без подписки с покупкой."""
from analyze import DB, OUT, save, dump
import pandas as pd

def main():
    first_free = None
    inventory=[]
    for path in sorted(DB.glob('user_connection_logs_*.csv')):
        count=missing=0;lo=hi=None
        for c in pd.read_csv(path,sep=';',dtype={'user_id':'int64','subscribe_id':str,'created_at':str},usecols=['user_id','subscribe_id','created_at'],chunksize=250000):
            count+=len(c);mask=c.subscribe_id.isna();missing+=int(mask.sum())
            a,b=c.created_at.min(),c.created_at.max()
            lo=a if lo is None else min(lo,a);hi=b if hi is None else max(hi,b)
            c['created_at']=pd.to_datetime(c.created_at,format='mixed',utc=True)
            f=c.loc[mask].groupby('user_id').created_at.min()
            if first_free is None:first_free=f
            else:first_free=pd.concat([first_free,f]).groupby(level=0).min()
        inventory.append({'file':path.name,'rows':count,'without_subscription':missing,'min_time':lo,'max_time':hi})
        print(path.name,count,flush=True)
    save(pd.DataFrame(inventory),'connection_inventory')
    b=pd.read_csv(OUT/'first_purchases.csv',dtype={'user_id':str})
    b['first_observed_no_subscription_connection']=b.user_id.astype('int64').map(first_free)
    b['days_observed_free_to_paid']=(pd.to_datetime(b.first_paid_at,format='mixed',utc=True)-pd.to_datetime(b.first_observed_no_subscription_connection,format='mixed',utc=True)).dt.total_seconds()/86400
    save(b[['user_id','first_paid_at','first_observed_no_subscription_connection','days_observed_free_to_paid','trial_evidence']],'activity_to_purchase')
    valid=b[b.days_observed_free_to_paid.ge(0)]
    q={'buyers':len(b),'buyers_with_prior_no_subscription_connection':len(valid),'median_days':valid.days_observed_free_to_paid.median(),'p25_days':valid.days_observed_free_to_paid.quantile(.25),'p75_days':valid.days_observed_free_to_paid.quantile(.75),'p90_days':valid.days_observed_free_to_paid.quantile(.9),'within_1_day':int(valid.days_observed_free_to_paid.le(1).sum()),'users_with_no_subscription_connections':len(first_free)}
    ads=None;total=0;lo=hi=None
    for c in pd.read_csv(DB/'adv_view_history.csv',sep=';',encoding='utf-8-sig',names=['id','user_id','created_at'],dtype=str,chunksize=250000):
        total+=len(c);a,b=c.created_at.min(),c.created_at.max()
        lo=a if lo is None else min(lo,a);hi=b if hi is None else max(hi,b)
        counts=c.groupby('user_id').size()
        ads=counts if ads is None else ads.add(counts,fill_value=0)
    q.update(ad_records=total,ad_users=len(ads),ad_min=lo,ad_max=hi,ad_median_records_per_user=ads.median(),ad_p90_records_per_user=ads.quantile(.9))
    dump(q,'activity_summary');print(q,flush=True)

if __name__=='__main__':main()
