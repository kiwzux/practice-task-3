"""Проверки пригодности идентификаторов и времён для продуктовых выводов."""
from analyze import read, save, dump, OUT
import pandas as pd
import hashlib,re

def main():
    d=read('devices',['device_identifier','device_name','user_id','os'])
    d=d.dropna(subset=['device_identifier'])
    c=pd.read_csv(OUT/'trial_device_candidates.csv',dtype={'user_id':str})
    hashes=set(c.device_hash)
    d['device_hash']=d.device_identifier.map(lambda x:hashlib.sha256(x.encode()).hexdigest())
    d=d[d.device_hash.isin(hashes)]
    g=d.groupby('device_hash').agg(accounts=('user_id','nunique'),device_names=('device_name','nunique'),identifier=('device_identifier','first'),os=('os',lambda x:','.join(sorted(set(x.dropna()))))).reset_index()
    g['kind']=g.identifier.map(lambda x:'uuid_like' if re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',x) else 'build_like' if re.match(r'^[A-Za-z0-9]{3,8}\.\d{6}\.',x) else 'other')
    counts=c.groupby('device_hash').user_id.nunique()
    g['trial_accounts']=g.device_hash.map(counts)
    # Значения UUID не публикуются; build-like — только форматная эвристика.
    g['build_example']=g.identifier.where(g.kind=='build_like','')
    save(g.drop(columns='identifier').sort_values('trial_accounts',ascending=False),'identifier_quality')
    b=pd.read_csv(OUT/'first_purchases.csv',dtype={'user_id':str})
    good=b[b.days_registration_to_paid.ge(0)]
    prior=b[b.trial_before_purchase]
    q={'candidate_identifiers_by_kind':g.kind.value_counts().to_dict(),'build_like_with_multiple_device_names':int(((g.kind=='build_like') & g.device_names.gt(1)).sum()),'uuid_candidates':int((g.kind=='uuid_like').sum()),'valid_registration_intervals':len(good),'registration_median_days':good.days_registration_to_paid.median(),'registration_p90_days':good.days_registration_to_paid.quantile(.9),'prior_trial_buyers':len(prior),'prior_trial_purchase_within_72h':int(prior.days_trial_to_paid.le(3).sum()),'prior_trial_purchase_after_72h':int(prior.days_trial_to_paid.gt(3).sum()),'prior_trial_median_days':prior.days_trial_to_paid.median()}
    save(b[b.days_registration_to_paid.lt(0)][['user_id','first_order_id','created_at','first_paid_at','days_registration_to_paid']],'negative_registration_intervals')
    # Систематический сдвиг почти на 3 часа: показываем чувствительность,
    # не исправляем исходные даты без документации о зоне сервера.
    b['days_registration_to_paid_assuming_user_msk'] = b.days_registration_to_paid + 3/24
    corrected=b[b.days_registration_to_paid_assuming_user_msk.ge(0)]
    q.update(negative_intervals_raw=int(b.days_registration_to_paid.lt(0).sum()),negative_intervals_after_3h=int(b.days_registration_to_paid_assuming_user_msk.lt(0).sum()),median_days_after_3h=corrected.days_registration_to_paid_assuming_user_msk.median())
    rows=[]
    for key,group in b.groupby('trial_evidence'):
        v=group.loc[group.days_registration_to_paid_assuming_user_msk.ge(0),'days_registration_to_paid_assuming_user_msk']
        rows.append({'group':key,'valid_users':len(v),'median_days':v.median(),'p90_days':v.quantile(.9),'within_1_day':int(v.le(1).sum())})
    save(pd.DataFrame(rows),'registration_timezone_sensitivity')
    save(b[['user_id','days_registration_to_paid','days_registration_to_paid_assuming_user_msk']],'registration_timing_sensitivity')
    dump(q,'quality_summary');print(q)

if __name__=='__main__':main()
