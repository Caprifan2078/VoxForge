import unittest
from audio_devices import AudioDevice,list_devices,choices,confirm_device,discord_pairs,cable_endpoint,filter_devices,confirm_live_route,discord_sources,discord_diagnostic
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
    def test_filter_stable_identity(self):
        self.assertEqual(filter_devices(self.devices,"cable wasapi"),[self.devices[1]])
        self.assertEqual(filter_devices(self.devices,"MME CABLE"),[self.devices[2]])
        self.assertEqual(filter_devices(self.devices,"duplex 2 in"),[self.devices[3]])
        self.assertEqual(filter_devices(self.devices,"   "),self.devices)
        self.assertEqual(filter_devices(self.devices,"absent"),[])
    def test_snapshot(self):
        self.assertEqual(confirm_device(self.devices[1],self.devices),1)
        for current in (self.devices[:1],list(reversed(self.devices)),list_devices([self.raw[0],{**self.raw[1],"name":"Other"},*self.raw[2:]],self.hosts)):
            with self.assertRaises(RuntimeError):confirm_device(self.devices[1],current)
    def test_discord_pairs(self):
        d=lambda i,n,h=0,inc=0,out=0:AudioDevice(i,n,h,'WASAPI' if h==0 else 'MME',inc,out)
        mic=d(0,'USB Microphone',inc=1)
        a=d(1,'CABLE Input (VB-Audio Virtual Cable)',out=2);b=d(2,'CABLE Output (VB-Audio Virtual Cable)',inc=2)
        c=d(3,'CABLE-A Input (VB-Audio Cable A)',out=2);e=d(4,'CABLE-A Output (VB-Audio Cable A)',inc=2)
        f=d(5,'CABLE-B Input',out=2);g=d(6,'CABLE-B Output',h=1,inc=2)
        h=d(7,'CABLE Input (VB-Audio Virtual Cable)',h=1,out=2);i=d(8,'CABLE Output (VB-Audio Virtual Cable)',h=1,inc=2)
        j=d(9,'Speakers Cable Input',out=2);k=d(10,'CABLE Input fake',inc=2)
        devices=[mic,a,b,c,e,f,g,h,i,j,k]
        self.assertEqual(discord_pairs(devices,mic),[(a,b),(c,e)])
        self.assertEqual(discord_pairs(devices,b),[])
        self.assertEqual(discord_pairs([mic,a],mic),[])
        self.assertEqual(discord_pairs([mic,a,b,d(11,'CABLE Output',inc=2)],mic),[])
        self.assertEqual(discord_pairs([mic,a,d(12,'CABLE Output',out=2)],mic),[])
        self.assertEqual(cable_endpoint(' cable-c INPUT (VB-Audio)'),('CABLE-C','input'))
        self.assertIsNone(cable_endpoint('CABLE Inputs'))
        self.assertIsNone(cable_endpoint('Not CABLE Input'))
    def test_route_revalidates_all_endpoints(self):
        mic=AudioDevice(0,"Mic",0,"WASAPI",1,0)
        out=AudioDevice(1,"CABLE Input",0,"WASAPI",0,2)
        peer=AudioDevice(2,"CABLE Output",0,"WASAPI",2,0)
        current=[mic,out,peer]
        self.assertEqual(confirm_live_route(mic,out,current,peer),(0,1))
        self.assertEqual(confirm_live_route(mic,out,current),(0,1))
        for changed in ([mic,out],
                        [mic,out,AudioDevice(2,"Other",0,"WASAPI",2,0)],
                        [mic,out,peer,AudioDevice(3,"CABLE Output",0,"WASAPI",2,0)]):
            with self.subTest(changed=changed):
                with self.assertRaises(RuntimeError):confirm_live_route(mic,out,changed,peer)
        for source,destination in ((out,peer),(mic,mic),(mic,self.devices[2])):
            with self.subTest(source=source,destination=destination):
                with self.assertRaises(RuntimeError):confirm_live_route(source,destination,current)
        self.assertEqual(confirm_live_route(mic,out,current),(0,1))

    def test_discord_filters_incompatible_mics_and_reports_missing_pair(self):
        mic=AudioDevice(0,"USB Mic",0,"WASAPI",1,0)
        other=AudioDevice(1,"USB Mic",1,"MME",1,0)
        out=AudioDevice(2,"CABLE Input",1,"MME",0,2)
        peer=AudioDevice(3,"CABLE Output",1,"MME",2,0)
        self.assertEqual(discord_sources([mic,other,out,peer]),[other])
        self.assertEqual(discord_sources([mic,out,peer]),[])
        self.assertIn("не обнаружен",discord_diagnostic([mic]))
        self.assertIn("MME",discord_diagnostic([mic,out,peer]))

    def test_empty(self):
        self.assertEqual(choices([],"input"),[])
        with self.assertRaises(ValueError):choices([],"wrong")
if __name__=="__main__":unittest.main()
