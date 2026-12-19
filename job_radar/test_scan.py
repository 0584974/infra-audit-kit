import unittest
from unittest.mock import patch
from scan import normalize, qualify, fetch_source, reconcile

S={'name':'Test','provider':'ashby','board':'test'}
def row(title='Senior Database Reliability Engineer', location='Estonia', workplace='Remote', desc='PostgreSQL; on-call rotation.', pay=''):
    r=normalize(S,dict(title=title,location=location,workplaceType=workplace,descriptionPlain=desc,jobUrl='https://jobs.ashbyhq.com/test/abc?utm_source=x',compensation={'compensationTierSummary':pay},isListed=True))
    return qualify(r)

class TestScan(unittest.TestCase):
    def test_role_geo_and_signals(self):
        r=row(pay='€6000–7000 per month')
        self.assertIn('EE',r['regions'])
        self.assertIn('on_call',r['flags'])
        self.assertEqual(r['pay'],'€6000–7000 per month')
        self.assertNotIn('?',r['url'])
        self.assertIn('unconfirmed',r['remote_eligibility'])
        self.assertNotIn('description',r)
        self.assertIsNone(row(title='Junior Data Engineer'))
        self.assertIsNone(row(location='New York'))
        self.assertIsNone(row(title='Senior Sales Engineer'))
    def test_description_pay_not_benefit(self):
        self.assertEqual(row(desc='Home office stipend of $500 per year.')['pay'],'')
        self.assertEqual(row(desc='Salary range: €6000 per month.')['pay'],'€6000 per month')
    def test_geo(self):
        self.assertIn('CH',row(location='Zurich',workplace='Hybrid')['regions'])
        self.assertIn('CH-onsite-or-unknown',row(location='Zurich',workplace='OnSite')['regions'])
        self.assertIn('EU-remote-eligibility-unconfirmed',row(location='Europe')['regions'])
        self.assertIsNone(row(location='Europe',desc='Must reside in Switzerland'))
    def test_baseline_changes_and_failure(self):
        good=[{'source':'Test','status':'ok','board_jobs':1}]
        fail=[{'source':'Test','status':'failed','error':'timeout'}]
        r=row()
        state,events=reconcile({},good,[r],'1')
        self.assertEqual(events,[])
        state,events=reconcile(state,fail,[],'2')
        self.assertEqual(events,[])
        self.assertEqual(state['jobs'][r['url']]['status'],'listed')
        state,events=reconcile(state,good,[],'3')
        self.assertEqual(events,[])
        state,events=reconcile(state,good,[],'4')
        self.assertEqual(events[0]['type'],'no_longer_matching_or_listed')
        state,events=reconcile(state,good,[r],'5')
        self.assertEqual(events[0]['type'],'relisted')
        state,events=reconcile(state,good,[row(pay='€6000')],'6')
        self.assertEqual(events[0]['fields'],['pay'])
    def test_provider_schema(self):
        with patch('scan.get_json',return_value={'jobs':[{'title':'Senior Data Engineer','location':'Tallinn','workplaceType':'Hybrid','jobUrl':'https://jobs.ashbyhq.com/test/123','isListed':True}]}):
            check,records=fetch_source(S)
            self.assertEqual(check['status'],'ok')
            self.assertEqual(len(records),1)
        with patch('scan.get_json',return_value={'bad':[]}):
            check,records=fetch_source(S)
            self.assertEqual(check['status'],'failed')
            self.assertEqual(records,[])
    def test_secondary_locations(self):
        r=normalize(S,{'title':'Senior Platform Engineer','location':'Berlin','secondaryLocations':[{'location':'Tallinn'}],'workplaceType':'Hybrid','jobUrl':'https://jobs.ashbyhq.com/test/x'})
        self.assertIn('EE',qualify(r)['regions'])

if __name__=='__main__': unittest.main()
