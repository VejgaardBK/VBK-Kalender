import datetime as dt
import unittest
from collect_tournaments import events, validate
class Tests(unittest.TestCase):
    def test_public_allowlist_and_mixed(self):
        a={1:dict(clubName="Gug",title="",dateFrom="2027-01-09",dateTo="2027-01-10",lastRegistration="2026-12-24",contactEmail="private-example@example.test")}
        c={1:dict(tournamentID=1,ageGroupCode="U13",classCode="B",classDateFrom="2027-01-09",classDateTo="2027-01-09",tournamentState=2),2:dict(tournamentID=1,ageGroupCode="SEN",classCode="A",classDateFrom="2027-01-10",classDateTo="2027-01-10",tournamentState=2),3:dict(tournamentID=1,ageGroupCode="U15",classCode="A",classDateFrom="2027-01-09",classDateTo="2027-01-09",tournamentState=1)}
        es,states=events(a,c,dt.date(2026,12,16),dt.date(2027,6,16))
        self.assertEqual(len(es),1);self.assertEqual(es[0]["audiences"],["Senior","Ungdom"]);self.assertEqual(len(es[0]["classes"]),2);self.assertNotIn("contactEmail",str(es));validate(es)
        with self.assertRaises(ValueError):validate(es+es)
if __name__=="__main__":unittest.main()
