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


if __name__=='__main__':unittest.main()
