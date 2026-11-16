"""Воспроизводимые расчёты третьей задачи. Python 3 + pandas; исходники не меняются."""
from pathlib import Path
import argparse, csv, hashlib, io, json, re, zipfile
from collections import Counter
import pandas as pd

BASE = Path(__file__).resolve().parent
DB = BASE / 'db'
OUT = BASE / 'results'
OUT.mkdir(exist_ok=True)

def read(name, cols=None):
    names = (DB/'db_structure'/f'{name}.csv').read_text(encoding='utf-8-sig').splitlines()[0].split(';')
    return pd.read_csv(DB/f'{name}.csv', sep=';', names=names, encoding='utf-8-sig', dtype=str, usecols=cols)

def save(d, name):
    d.to_csv(OUT/f'{name}.csv', index=False)

def dump(data, name):
    (OUT/f'{name}.json').write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str)+'\n')

def dates(s):
    # Наивные серверные timestamps принимаем за UTC; явные смещения приводим к UTC.
    return pd.to_datetime(s, format='mixed', errors='coerce', utc=True)

def database():
    u = read('users', ['id','created_at','trial_used_at','deleted_at','role'])
    o = read('orders')
    d = read('devices', ['id','user_id','device_identifier','client_type','os'])
    s = read('subscribe', ['id','user_id','order_id','product_id'])
    assert u.id.is_unique and o.id.is_unique and d.id.is_unique and s.id.is_unique
    q = {'users':len(u),'orders':len(o),'devices':len(d),'subscriptions':len(s),
         'orders_missing_user':int((~o.user_id.isin(u.id)).sum()),
         'devices_missing_user':int((~d.user_id.isin(u.id)).sum()),
         'subscriptions_missing_order':int((s.order_id.notna() & ~s.order_id.isin(o.id)).sum()),
         'users_trial_marker':int(u.trial_used_at.notna().sum()),
         'device_identifier_present':int(d.device_identifier.notna().sum())}
    for col in ['created_at','updated_at']:
        o[col] = dates(o[col])
    u['created_at'] = dates(u.created_at)
    u['trial_used_at'] = dates(u.trial_used_at)
    q.update(user_min=str(u.created_at.min()),user_max=str(u.created_at.max()),order_min=str(o.created_at.min()),order_max=str(o.created_at.max()))
    save(o.groupby(['status','trial'],dropna=False).size().rename('orders').reset_index(),'order_status')
    # trial=t исключает пробную оплату из полноценных покупок.
    paid = o[(o.status=='paid') & (o.trial=='f') & (pd.to_numeric(o.amount)>0)].copy()
    trial = o[(o.status=='paid') & (o.trial=='t')].copy()
    first = paid.sort_values(['updated_at','id']).drop_duplicates('user_id')
    first_trial = trial.groupby('user_id').updated_at.min()
    b = first[['user_id','id','created_at','updated_at']].rename(columns={'id':'first_order_id','created_at':'order_created_at','updated_at':'first_paid_at'})
    b = b.merge(u[['id','created_at','trial_used_at']],left_on='user_id',right_on='id',how='left',validate='many_to_one').drop(columns='id')
    b['first_trial_order_at'] = b.user_id.map(first_trial)
    b['earliest_trial_at'] = b[['trial_used_at','first_trial_order_at']].min(axis=1)
    b['trial_before_purchase'] = b.earliest_trial_at.notna() & (b.earliest_trial_at<=b.first_paid_at)
    b['trial_evidence'] = 'no_trial_record'
    b.loc[b.earliest_trial_at.notna(),'trial_evidence']='trial_after_purchase'
    b.loc[b.trial_before_purchase,'trial_evidence']='trial_before_or_at_purchase'
    b['days_registration_to_paid'] = (b.first_paid_at-b.created_at).dt.total_seconds()/86400
    b['days_trial_to_paid'] = (b.first_paid_at-b.earliest_trial_at).dt.total_seconds()/86400
    save(b,'first_purchases')
    stats=[]
    for name,g in b.groupby('trial_evidence'):
        valid=g.loc[g.days_registration_to_paid>=0,'days_registration_to_paid']
        stats.append({'group':name,'users':len(g),'median_days':valid.median(),'p25_days':valid.quantile(.25),'p75_days':valid.quantile(.75),'p90_days':valid.quantile(.9),'within_1_day':int(valid.le(1).sum()),'negative_intervals':int(g.days_registration_to_paid.lt(0).sum())})
    save(pd.DataFrame(stats),'purchase_summary')
    q.update(paid_nontrial_orders=len(paid),buyers=len(b),paid_trial_orders=len(trial),trial_order_users=trial.user_id.nunique(),negative_purchase_intervals=int(b.days_registration_to_paid.lt(0).sum()),paid_orders_without_subscription=int((~paid.id.isin(s.order_id)).sum()))
    # Индикатор риска: несколько разных аккаунтов с триалом на одном непустом device_identifier.
    trial_ids=set(u.loc[u.trial_used_at.notna(),'id']) | set(trial.user_id)
    pairs=d.dropna(subset=['device_identifier']).drop_duplicates(['device_identifier','user_id'])
    counts=pairs.groupby('device_identifier').user_id.nunique()
    tp=pairs[pairs.user_id.isin(trial_ids)].copy()
    tc=tp.groupby('device_identifier').user_id.nunique()
    suspicious=tc[tc>=2]
    q.update(multi_account_identifiers=int(counts.ge(2).sum()),trial_shared_identifiers=len(suspicious),trial_users_on_shared_identifiers=tp.loc[tp.device_identifier.isin(suspicious.index),'user_id'].nunique(),max_trial_accounts_per_identifier=int(tc.max()))
    # Хеш нужен лишь как стабильная ссылка на исходный идентификатор, не как доказательство личности.
    tp=tp[tp.device_identifier.isin(suspicious.index)].copy()
    tp['device_hash']=tp.device_identifier.map(lambda x:hashlib.sha256(x.encode()).hexdigest())
    tp=tp.merge(u[['id','created_at','trial_used_at']],left_on='user_id',right_on='id',validate='many_to_one')
    tp['first_trial_order_at']=tp.user_id.map(first_trial)
    tp['trial_at']=tp[['trial_used_at','first_trial_order_at']].min(axis=1)
    tp['paid_trial_orders']=tp.user_id.map(trial.groupby('user_id').size()).fillna(0).astype(int)
    tp['nontrial_paid_orders']=tp.user_id.map(paid.groupby('user_id').size()).fillna(0).astype(int)
    save(tp[['device_hash','user_id','created_at','trial_at','paid_trial_orders','nontrial_paid_orders']].sort_values(['device_hash','trial_at']),'trial_device_candidates')
    paid_tc=pairs[pairs.user_id.isin(set(trial.user_id))].groupby('device_identifier').user_id.nunique()
    q['identifiers_with_multiple_paid_trial_accounts']=int(paid_tc.ge(2).sum())
    summary=tp.groupby('device_hash').agg(trial_accounts=('user_id','nunique'),first_trial=('trial_at','min'),last_trial=('trial_at','max'),nontrial_orders=('nontrial_paid_orders','sum')).reset_index()
    save(summary.sort_values(['trial_accounts','device_hash'],ascending=[False,True]),'trial_devices_summary')
    save(d.groupby(['client_type','os'],dropna=False).size().rename('devices').reset_index(),'device_platforms')
    save(o.groupby(['provider_id','trial','status'],dropna=False).size().rename('orders').reset_index(),'payment_funnel')
    # Возврат к оплате после неуспешного заказа: только наблюдаемый последующий заказ.
    failed=o[o.status=='failed'].groupby('user_id').created_at.min()
    later=paid.groupby('user_id').updated_at.max()
    q.update(failed_order_users=len(failed),failed_users_with_later_nontrial_payment=int((later.reindex(failed.index)>failed).sum()))
    dump(q,'database_summary')
    print(json.dumps(q,ensure_ascii=False,indent=2),flush=True)

PATTERNS={
 'http401':r'Received 401 error',
 'refresh_success':r'Tokens refreshed successfully',
 'refresh_wait':r'Waiting for existing token refresh',
 'network_exception':r'\[E\].*Network Exception',
 'connection_reset':r'Connection reset by peer',
 'config400':r'Error getting server config:.*status=400',
 'traffic_limit':r'Realtime disconnect received.*reason=DisconnectReason\.trafficLimitReached',
 'time_limit':r'Realtime disconnect received.*reason=DisconnectReason\.timeLimitReached',
 'boost_request':r' to api/v1/user/boost-trafic',
 'resumed_error':r'Exception occurred on app resumed',
}

def logs():
    compiled={k:re.compile(v) for k,v in PATTERNS.items()}
    inventory=[]; matches=[]; unique_files={}; errors=[]; other_names=Counter()
    with zipfile.ZipFile(DB/'logs.zip') as outer:
        archives=sorted(i.filename for i in outer.infolist() if i.filename.endswith('.zip'))
        for ai,path in enumerate(archives,1):
            uid=path.split('/')[1]
            try:
                with zipfile.ZipFile(io.BytesIO(outer.read(path))) as inner:
                    for item in inner.infolist():
                        if item.is_dir():continue
                        # Полностью анализируем текстовые журналы приложения. Сетевые access/error
                        # не содержат действий интерфейса и не входят в знаменатель паттернов.
                        is_app=item.filename.endswith('.log') or Path(item.filename).name=='peepster_logs.txt'
                        inventory.append({'archive':path,'user_id':uid,'file':item.filename,'bytes':item.file_size,'app_log':is_app})
                        if not is_app:
                            other_names[Path(item.filename).name]+=1;continue
                        raw=inner.read(item); digest=hashlib.sha256(raw).hexdigest()
                        key=(uid,digest)
                        if key in unique_files:continue
                        unique_files[key]=1
                        lines=raw.decode('utf-8-sig',errors='replace').splitlines()
                        for line_no,line in enumerate(lines,1):
                            for label,pat in compiled.items():
                                if pat.search(line):
                                    timestamp=re.search(r'20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?',line)
                                    # Сохраняем местоположение и тип, а не токены/полные строки.
                                    matches.append({'user_id':uid,'archive':path,'file':item.filename,'line':line_no,'file_sha256':digest,'pattern':label,'time':timestamp.group() if timestamp else ''})
            except (zipfile.BadZipFile,RuntimeError,NotImplementedError) as exc:
                errors.append({'archive':path,'error':str(exc)})
            if ai%100==0:print(f'Логи: {ai}/{len(archives)}, совпадений {len(matches)}',flush=True)
    inv=pd.DataFrame(inventory); m=pd.DataFrame(matches)
    save(inv,'log_inventory'); save(m,'log_matches')
    # Одинаковые события могут повторяться в перекрывающихся файлах. Для частот
    # используем пользователей, для примеров последовательностей — один файл.
    agg=m.groupby('pattern').agg(matching_lines=('pattern','size'),users=('user_id','nunique'),archives=('archive','nunique')).reset_index()
    save(agg,'log_patterns')
    seq=[]
    for (uid,path,file),g in m.groupby(['user_id','archive','file'],sort=True):
        ordered=g.sort_values('line')
        for a,b in [('http401','refresh_success'),('traffic_limit','config400'),('time_limit','config400')]:
            aa=ordered[ordered.pattern==a];bb=ordered[ordered.pattern==b]
            for _,start in aa.iterrows():
                after=bb[bb.line>start.line]
                if after.empty or not start.time:continue
                end=after.iloc[0]
                if not end.time:continue
                seconds=(pd.Timestamp(end.time)-pd.Timestamp(start.time)).total_seconds()
                if 0<=seconds<=300:
                    seq.append({'user_id':uid,'archive':path,'file':file,'pattern':a+' -> '+b,'start_line':start.line,'end_line':end.line,'seconds':seconds})
                    break
    save(pd.DataFrame(seq),'log_sequences')
    q={'archives':len(archives),'archive_users':len(set(p.split('/')[1] for p in archives)), 'files':len(inv),'app_files':int(inv.app_log.sum()),'unique_app_files_per_user':len(unique_files),'users_with_app_logs':inv.loc[inv.app_log,'user_id'].nunique(),'skipped_network_files':dict(other_names),'errors':errors}
    dump(q,'logs_summary');print(json.dumps(q,ensure_ascii=False,indent=2),flush=True);print(agg.to_string(index=False),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--part',choices=['database','logs','all'],default='all');args=parser.parse_args()
    if args.part in ('database','all'):database()
    if args.part in ('logs','all'):logs()
