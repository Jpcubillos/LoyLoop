import base64
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from cryptography.exceptions import InvalidTag
from loyalty.xp_policy import activity_xp, progress
from loyalty.plan_policy import catalog, PlanConfigurationError
from loyalty.offer_policy import condition_reasons, snapshot
from scripts.encrypted_backup import encrypt_stream, decrypt_archive, load_key, prune_verified, file_sha256
from scripts.alert_receiver import normalize

class Batch2Tests(unittest.TestCase):
    def test_xp_independent_and_boundaries(self):
        self.assertEqual([activity_xp(x) for x in ['visit','purchase','reward_redeem']], [10,20,0])
        for value,level in [(0,'Bronce'),(999,'Bronce'),(1000,'Plata'),(2499,'Plata'),(2500,'Oro'),(5000,'Platino')]:
            self.assertEqual(progress(value)['level'],level)
        self.assertTrue(progress(5000)['atMaxLevel'])
        with self.assertRaises(ValueError): progress(-1)

    def test_plan_configuration_and_fail_closed(self):
        self.assertEqual([r['code'] for r in catalog('')], ['STARTER','GROWTH','PRO'])
        self.assertIsNone(catalog('')[0]['price'])
        row=catalog(json.dumps({'STARTER':{'priceCents':100,'currency':'COP','limits':{'staff':1},'capabilities':{'campaigns':False}}}))[0]
        self.assertEqual(row['limits']['staff'],1)
        self.assertFalse(row['capabilities']['campaigns'])
        for raw in ['[]','{"WRONG":{}}','{"PRO":{"limits":{"staff":-1}}}','{"PRO":{"priceCents":true}}']:
            with self.assertRaises(PlanConfigurationError): catalog(raw)

    def test_eligibility_uses_local_policy_not_debit(self):
        business=SimpleNamespace(local_tier_rules=[{'version':2,'thresholds':[50,150,300],'effectiveFrom':None}])
        self.assertEqual(condition_reasons(business=business,points=150,stamps=3,minimum_tier='Distinguido',minimum_stamps=3),[])
        self.assertEqual(len(condition_reasons(business=business,points=149,stamps=2,minimum_tier='Distinguido',minimum_stamps=3)),2)
        offer=SimpleNamespace(offer_version=2,minimum_tier='VIP',name='Offer',location_scope=['a'])
        self.assertEqual(snapshot(offer)['version'],2)

    def test_encrypted_backup_integrity_and_retention(self):
        key=load_key(base64.b64encode(b'A'*32).decode())
        with self.assertRaises(ValueError): load_key('bad')
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)/'20260101T000000Z-test';d.mkdir();p=d/'database.dump.enc'
            plain=b'private-test-data'*1024
            with p.open('wb') as f: encrypt_stream(io.BytesIO(plain),f,key)
            self.assertNotIn(plain,p.read_bytes());self.assertEqual(decrypt_archive(p,key),plain)
            with self.assertRaises(InvalidTag): decrypt_archive(p,b'B'*32)
            original=p.read_bytes();p.write_bytes(original[:-1]+bytes([original[-1]^1]))
            with self.assertRaises(InvalidTag): decrypt_archive(p,key)
            p.write_bytes(original)
            (d/'evidence.json').write_text(json.dumps({'timestamp_utc':d.name,'restore':'passed','encryption':'AES-256-GCM','archive_sha256':file_sha256(p)}))
            (d/'keep.txt').write_text('retain')
            self.assertEqual(prune_verified(tmp,30,now=datetime(2026,12,6,tzinfo=timezone.utc)),1)
            self.assertFalse(p.exists());self.assertTrue((d/'keep.txt').exists())

    def test_security_alert_sink_drops_sensitive_fields(self):
        rows=normalize({'alerts':[{'status':'firing','labels':{'alertname':'LoyLoopSecurityDenials','severity':'warning','secret':'not logged'},'annotations':{'token':'not logged'}}]})
        self.assertEqual(rows[0]['alert'],'LoyLoopSecurityDenials')
        self.assertNotIn('not logged',json.dumps(rows))
