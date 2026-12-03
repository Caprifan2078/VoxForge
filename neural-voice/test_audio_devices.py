import unittest
from audio_devices import list_devices,choices,confirm_device
class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.hosts=[{"name":"WASAPI"},{"name":"MME"}]
        self.raw=[{"name":"Mic","hostapi":0,"max_input_channels":1,"max_output_channels":0},
                  {"name":"Cable","hostapi":0,"max_input_channels":0,"max_output_channels":2},
                  {"name":"Cable","hostapi":1,"max_input_channels":0,"max_output_channels":2},
                  {"name":"Duplex","hostapi":0,"max_input_channels":2,"max_output_channels":2}]
        self.devices=list_devices(self.raw,self.hosts)
    def test_compatible(self):
        self.assertEqual([d.index for d in choices(self.devices,"input")],[0,3])
        self.assertEqual([d.index for d in choices(self.devices,"output",self.devices[0])],[1,3])
        self.assertEqual([d.index for d in choices(self.devices,"output",self.devices[3])],[1])
        self.assertNotEqual(self.devices[1].label,self.devices[2].label)
    def test_snapshot(self):
        self.assertEqual(confirm_device(self.devices[1],self.devices),1)
        for current in (self.devices[:1],list(reversed(self.devices)),list_devices([self.raw[0],{**self.raw[1],"name":"Other"},*self.raw[2:]],self.hosts)):
            with self.assertRaises(RuntimeError):confirm_device(self.devices[1],current)
    def test_empty(self):
        self.assertEqual(choices([],"input"),[])
        with self.assertRaises(ValueError):choices([],"wrong")
if __name__=="__main__":unittest.main()
