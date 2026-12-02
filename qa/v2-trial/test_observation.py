"""Regression checks for an ordinary fast post-dispatch claim and true Flow changes."""
import json
from pathlib import Path
import tempfile
import unittest
from observe import bracket


class ObservedHistory(unittest.TestCase):
    def pair(self,**change):
        before=dict(begin=9.9,end=9.99,process='connected',version=31,source='same Flow rows',snapshot='unclaimed')
        after=dict(before,begin=10.05,end=10.06,snapshot='now claimed')
        after.update(change)
        with tempfile.TemporaryDirectory() as d:
            timeline=Path(d)/'timeline'
            timeline.write_text(json.dumps(before)+'\n'+json.dumps(after)+'\n')
            return bracket(10.0,timeline)

    def test_post_send_claim_preserves_source_and_prior_ownership(self):
        result=self.pair()
        self.assertEqual(result['before']['snapshot'],'unclaimed')
        self.assertEqual(result['after']['snapshot'],'now claimed')

    def test_changed_flow_rows_do_not_confirm_send(self):
        self.assertIsNone(self.pair(source='text edited'))
        self.assertIsNone(self.pair(version=32))

    def test_missed_heartbeats_do_not_confirm_send(self):
        self.assertIsNone(self.pair(begin=40))
        self.assertIsNone(self.pair(process='restarted'))


class FrozenDependencies(unittest.TestCase):
    def test_hash_changes_and_missing_files_are_reported(self):
        import hashlib
        from unittest.mock import patch
        import components
        from inventory import save
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            expected={}
            for arm in ('v1','v2'):
                folder=root/'builds'/arm
                folder.mkdir(parents=True)
                file=folder/'pitch.py'
                file.write_bytes(b'original')
                expected[str(file)]=hashlib.sha256(file.read_bytes()).hexdigest()
            save(root/'freeze.json',{arm:{'pitch.py':'pinned'} for arm in ('v1','v2')})
            save(root/'component-lock.json',dict(expected=expected,extra=[]))
            with patch.object(components,'ROOT',root),patch.object(components,'support_files',return_value=set()):
                self.assertEqual(components.verify(),[])
                self.assertEqual(components.verify(),[])
                file.write_bytes(b'modified')
                self.assertTrue(any('hash mismatch' in s for s in components.verify()))
                file.rename(file.with_suffix('.unavailable'))
                self.assertTrue(any('FileNotFoundError' in s for s in components.verify()))


class NativeImages(unittest.TestCase):
    def test_current_media_order_and_detail_are_part_of_proof(self):
        from native import current_structure
        text={'type':'input_text','text':'Question'}
        image={'type':'input_image','detail':'high','image_url':'data:image/png;base64,aW1hZ2U='}
        self.assertNotEqual(current_structure([text,image]),current_structure([image,text]))
        self.assertNotEqual(current_structure([image]),current_structure([dict(image,detail='low')]))


if __name__=='__main__':unittest.main()
