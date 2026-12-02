import builtins
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
class IsolationTests(unittest.TestCase):
 def test_host_import_blocks_heavy_dependencies(self):
  code="""import builtins,sys
sys.path.insert(0,sys.argv[1]);original=builtins.__import__
def guarded(name,*a,**kw):
 if name.split('.')[0] in {'numpy','matplotlib','zstandard','scipy','git'}:raise RuntimeError('Forbidden host import: '+name)
 return original(name,*a,**kw)
builtins.__import__=guarded
import shaketune
from shaketune.isolated_bridge import GraphCreatorFactory,ShakeTuneProcess
print('host isolation OK')
"""
  p=subprocess.run([sys.executable,'-c',code,str(ROOT)],capture_output=True,text=True);self.assertEqual(p.returncode,0,p.stdout+p.stderr)
 def test_clean_constructor_without_site_import_side_effects(self):
  code = "import sys,types;sys.path.insert(0,sys.argv[1]);extras=types.ModuleType('extras');extras.__path__=[];sys.modules['extras']=extras;from shaketune.shaketune import ShakeTune;from types import SimpleNamespace as N;printer=N(register_event_handler=lambda *a:None,lookup_object=lambda name:N(respond_info=lambda msg:None));config=N(get_printer=lambda:printer);ShakeTune._initialize_config=lambda self,c:(None,600,False);ShakeTune._register_commands=lambda self:None;st=ShakeTune(config);assert st.IN_DANGER is False"
  p=subprocess.run([sys.executable,'-S','-c',code,str(ROOT)],capture_output=True,text=True);self.assertEqual(p.returncode,0,p.stdout+p.stderr)
 def test_configuration_motor_and_test_params_roundtrip(self):
  from shaketune.isolated_bridge import encode
  from shaketune.helpers.motors_config_parser import Motor
  from shaketune.helpers.resonance_test import testParams
  from isolated_worker import decode
  m=Motor('stepper_x');m._config={'run_current':.7};m._registers={'CHOPCONF':{'toff':3}}
  p=testParams('PULSE-ONLY',5,135,150,1,400,1.2)
  values=decode(json.loads(json.dumps(encode([m,p,Path('/tmp/a')]))))
  self.assertEqual(values[0]._config,m._config);self.assertEqual(values[1],p);self.assertEqual(values[2],Path('/tmp/a'))
 def test_no_parent_os_exit_timeout(self):
  from shaketune.isolated_bridge import ShakeTuneProcess
  self.assertNotIn('os._exit',__import__('inspect').getsource(ShakeTuneProcess))
 def test_stdata_writer_roundtrip(self):
  from shaketune.helpers.accelerometer import MeasurementsManager
  with tempfile.TemporaryDirectory() as td:
   output=Path(td)/'sample.stdata';payload={'name':'test','samples':[[0,1,2,3],[.001,2,3,4]]}
   p=subprocess.run([sys.executable,str(ROOT/'isolated_worker.py'),'--writer',str(output)],input=json.dumps(payload)+'\n',text=True,capture_output=True)
   self.assertEqual(p.returncode,0,p.stderr);manager=MeasurementsManager(2);self.assertEqual(manager.load_from_stdata(output),[payload])
 def test_measurement_manager_external_writer(self):
  from shaketune.helpers.accelerometer import MeasurementsManager
  class Reactor:
   def monotonic(self):return time.monotonic()
   def pause(self,t):time.sleep(max(0,t-time.monotonic()));return time.monotonic()
  with tempfile.TemporaryDirectory() as td:
   output=Path(td)/'captured.stdata';m=MeasurementsManager(2,Reactor(),output)
   with patch('shaketune.helpers.accelerometer.analysis_python',return_value=Path(sys.executable)):
    m.add_measurement('capture',[(0,1,2,3),(.001,2,3,4)])
   m.save_stdata();reader=MeasurementsManager(2);self.assertEqual(len(reader.load_from_stdata(output,strict=True)[0]['samples']),2)
 def test_full_host_bridge_worker_roundtrip(self):
  import math
  from shaketune.isolated_bridge import GraphProxy,ShakeTuneProcess
  from shaketune.shaketune_config import ShakeTuneConfig
  class Reactor:
   def monotonic(self):return time.monotonic()
   def pause(self,t):time.sleep(max(0,t-time.monotonic()));return time.monotonic()
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);data=root/'raw.csv'
   with data.open('w') as f:
    f.write('#time,accel_x,accel_y,accel_z\n')
    for i in range(8192):
     t=i/3200.;a=100*math.sin(2*math.pi*80*t);f.write('%.7f,%.7f,%.7f,%.7f\n'%(t,a,.5*a,.25*a))
   conf=ShakeTuneConfig(root,10,True,2,200,100);out=root/'static_freq/result';out.parent.mkdir()
   graph=GraphProxy('static frequency',conf);graph.configure(80,2.56,150);graph.define_output_target(out)
   proc=ShakeTuneProcess(conf,Reactor(),graph,timeout=60)
   with patch('shaketune.isolated_bridge.analysis_python',return_value=Path(sys.executable)):proc.run(str(data))
   proc.wait_for_completion();self.assertTrue(proc._log.closed);self.assertEqual(proc._process.returncode,0)
   self.assertGreater(out.with_suffix('.png').stat().st_size,1000)
 def test_synthetic_static_graph_worker(self):
  import math
  from shaketune.isolated_bridge import encode
  from shaketune.shaketune_config import ShakeTuneConfig
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);data=root/'raw.csv'
   with data.open('w') as f:
    f.write('#time,accel_x,accel_y,accel_z\n')
    for i in range(8192):
     t=i/3200.;a=100*math.sin(2*math.pi*80*t);f.write('%.7f,%.7f,%.7f,%.7f\n'%(t,a,.5*a,.25*a))
   conf=ShakeTuneConfig(root,10,True,2,200,100);out=root/'static_freq/result';out.parent.mkdir()
   request={'kind':'static frequency','config':encode(vars(conf)),'args':[80,2.56,150],'kwargs':{},'output':str(out),'files':[str(data)]}
   job=root/'job.json';job.write_text(json.dumps(request));p=subprocess.run([sys.executable,str(ROOT/'isolated_worker.py'),str(job)],capture_output=True,text=True,timeout=60)
   self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertGreater(out.with_suffix('.png').stat().st_size,1000)
if __name__=='__main__':unittest.main()
