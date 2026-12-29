import os,tempfile,unittest
import server
class StudyTests(unittest.TestCase):
    def setUp(self):
        self.d=tempfile.TemporaryDirectory();server.DB=os.path.join(self.d.name,"test.db")
    def tearDown(self):self.d.cleanup()
    def test_create_update_delete(self):
        k=server.add_task({"title":"Revise arrays","subject":"DSA","due":"2027-01-02"})
        self.assertEqual(len(server.get_tasks()),1);self.assertEqual(server.get_tasks()[0]["priority"],"Normal")
        self.assertEqual(server.finish_task(k,True),1)
        self.assertEqual(server.get_tasks()[0]["done"],1)
        self.assertEqual(server.remove_task(k),1)
        self.assertEqual(server.get_tasks(),[])
    def test_priority(self):
        server.add_task({"title":"normal","subject":"DSA"});server.add_task({"title":"urgent","subject":"ML","priority":"High"});self.assertEqual(server.get_tasks()[0]["title"],"urgent")
    def test_invalid(self):
        for data in ({},{"title":"T","subject":"S","due":"bad-date"}):
            with self.assertRaises(ValueError):server.add_task(data)
if __name__=="__main__":unittest.main()
