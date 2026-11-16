"""Согласованность расчётов, исходных примеров и локальных ссылок в отчётах."""
from pathlib import Path
import json,re,zipfile,io
import pandas as pd
from analyze import BASE,OUT

def main():
    db=json.loads((OUT/'database_summary.json').read_text())
    b=pd.read_csv(OUT/'first_purchases.csv',dtype={'user_id':str})
    assert b.user_id.is_unique and len(b)==db['buyers']
    summary=pd.read_csv(OUT/'purchase_summary.csv')
    assert summary.users.sum()==len(b)
    assert (b.trial_before_purchase==(b.trial_evidence=='trial_before_or_at_purchase')).all()
    c=pd.read_csv(OUT/'trial_device_candidates.csv',dtype={'user_id':str})
    assert not c.duplicated(['device_hash','user_id']).any()
    assert c.groupby('device_hash').user_id.nunique().ge(2).all()
    assert c.device_hash.nunique()==db['trial_shared_identifiers']
    seq=pd.read_csv(OUT/'log_sequences.csv')
    assert seq.seconds.between(0,300).all() and (seq.end_line>seq.start_line).all()
    ls=json.loads((OUT/'logs_summary.json').read_text());assert not ls['errors']
    with zipfile.ZipFile(BASE/'db/logs.zip') as z:
        assert len([n for n in z.namelist() if n.endswith('.zip')])==ls['archives']
        with zipfile.ZipFile(io.BytesIO(z.read('logs/1000770/DAO2BF59R0.zip'))) as inner:
            lines=inner.read(' 2026-09-20T21.25.03.025.log').decode().splitlines()
            assert 'Status code: 200' in lines[329]
            assert 'status=400' in lines[372] and 'status=400' in lines[481]
    for path in [BASE/'README.md',BASE/'report.md',BASE/'DATA.md']:
        for ref in re.findall(r'\]\(([^)]+)\)',path.read_text()):
            if re.match(r'\w+://|#',ref):continue
            assert (path.parent/ref.split('#')[0]).exists(),(path,ref)
    print('Проверены покупатели, кандидаты триала, последовательности логов и исходный пример HTTP 400.')
    print('Все локальные ссылки README, report.md и DATA.md существуют.')

if __name__=='__main__':main()
