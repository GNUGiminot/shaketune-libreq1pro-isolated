import importlib.util,json,os,sys,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ['SHAKETUNE_IN_CLI']='1'
from shaketune.helpers.accelerometer import MeasurementsManager
from shaketune.helpers.measurement_data import validate_measurement
from shaketune.isolated_bridge import ShakeTuneProcess,GraphProxy
from shaketune.shaketune_config import ShakeTuneConfig
from isolated_worker import load_measurement_files

class Reactor:
    def monotonic(self):return time.monotonic()
    def pause(self,t):time.sleep(max(0,t-time.monotonic()));return time.monotonic()

def payload(name='sample'):
    return {'name':name,'samples':[[0,1,2,3],[.001,2,3,4]]}

def stdata(path,measurements):
    import zstandard
    path.write_bytes(zstandard.ZstdCompressor().compress(b''.join((json.dumps(x)+'\n').encode() for x in measurements)))

class DataTests(unittest.TestCase):
    def test_invalid_values_rejected(self):
        for rows in [[],[[0,1,2,3]],[[0,1,2,3],[0,2,3,4]],[[0,1,2,3],[1,float('nan'),3,4]],[[0,1,2,3],[1,2,3]],[[0,1,2,3],['1',2,3,4]]]:
            with self.subTest(rows=rows),self.assertRaises(ValueError):validate_measurement({'name':'test','samples':rows})
    def test_complete_frame_and_concatenated_frames(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'a.stdata';stdata(p,[payload()])
            import zstandard
            p.write_bytes(p.read_bytes()+zstandard.ZstdCompressor().compress(b''))
            self.assertEqual(len(MeasurementsManager(2).load_from_stdata(p,strict=True)),1)
    def test_truncated_frame_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'a.stdata';stdata(p,[payload()]);p.write_bytes(p.read_bytes()[:-2])
            with self.assertRaises(ValueError):MeasurementsManager(2).load_from_stdata(p,strict=True)
    def test_multiple_stdata_inputs_all_retained(self):
        with tempfile.TemporaryDirectory() as td:
            a,b=Path(td)/'a.stdata',Path(td)/'b.stdata';stdata(a,[payload('A')]);stdata(b,[payload('B')])
            m=MeasurementsManager(2);load_measurement_files(m,[a,b]);self.assertEqual([x['name'] for x in m.measurements],['A','B'])
    def test_one_invalid_input_aborts_whole_batch(self):
        with tempfile.TemporaryDirectory() as td:
            a,b=Path(td)/'a.stdata',Path(td)/'b.stdata';stdata(a,[payload()]);b.write_bytes(b'bad data')
            m=MeasurementsManager(2)
            with self.assertRaises(ValueError):load_measurement_files(m,[a,b])
            self.assertEqual(m.measurements,[])
    def test_failed_publication_preserves_previous_and_new_raw(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'a.stdata';out.write_bytes(b'old')
            m=MeasurementsManager(2,Reactor(),out);temp=m._temp_file;temp.write_bytes(b'new')
            m._writer_process=Mock();m._writer_process.is_alive.return_value=False;m._writer_process.exitcode=0
            with patch('shaketune.helpers.accelerometer.os.replace',side_effect=OSError('full disk')):
                with self.assertRaises(RuntimeError):m.save_stdata()
            self.assertEqual(out.read_bytes(),b'old');self.assertEqual(temp.read_bytes(),b'new')
            m.__del__();self.assertTrue(temp.exists())
    def test_writer_timeout_terminates_only_relay(self):
        with tempfile.TemporaryDirectory() as td:
            m=MeasurementsManager(2,Reactor(),Path(td)/'a.stdata')
            m._writer_process=Mock();m._writer_process.is_alive.return_value=True
            with self.assertRaises(TimeoutError):m.save_stdata(timeout=0)
            m._writer_process.terminate.assert_called_once()
            m._writer_process.join.assert_called_once_with(timeout=5)
    def test_failed_writer_preserves_raw(self):
        with tempfile.TemporaryDirectory() as td:
            m=MeasurementsManager(2,Reactor(),Path(td)/'a.stdata');temp=m._temp_file;temp.write_bytes(b'partial')
            m._writer_process=Mock();m._writer_process.is_alive.return_value=False;m._writer_process.exitcode=1
            with self.assertRaises(RuntimeError):m.save_stdata()
            m.__del__();self.assertTrue(temp.exists())

class PublicationTests(unittest.TestCase):
    def test_graph_render_failure_preserves_graph_and_raw(self):
        from shaketune.graph_creators.graph_creator import GraphCreator
        with tempfile.TemporaryDirectory() as td:
            base=Path(td)/'graph';base.with_suffix('.png').write_bytes(b'old graph');base.with_suffix('.stdata').write_bytes(b'raw')
            target=SimpleNamespace(_output_target=base,_config=SimpleNamespace(dpi=100,keep_raw_data=False))
            def fail(path,**kwargs):Path(path).write_bytes(b'partial');raise OSError('disk full')
            fig=SimpleNamespace(savefig=fail)
            with self.assertRaises(OSError):GraphCreator._save_figure(target,fig)
            self.assertEqual(base.with_suffix('.png').read_bytes(),b'old graph')
            self.assertEqual(base.with_suffix('.stdata').read_bytes(),b'raw')
    def test_offline_manifest_rejects_modified_wheel(self):
        from verify_offline import verify
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'offline').mkdir();(root/'offline/x.whl').write_bytes(b'changed')
            (root/'offline/SHA256SUMS').write_text('0'*64+'  x.whl\n')
            with self.assertRaises(ValueError):verify(root)


class ProcessTests(unittest.TestCase):
    def setup_process(self,td):
        conf=ShakeTuneConfig(Path(td));graph=GraphProxy('static frequency',conf);graph.define_output_target(Path(td)/'graph')
        return ShakeTuneProcess(conf,Reactor(),graph,timeout=.001)
    def test_popen_failure_closes_log(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.setup_process(td);f=Path(td)/'raw.stdata';f.write_bytes(b'raw')
            with patch('shaketune.isolated_bridge.analysis_python',return_value=Path(sys.executable)),patch('shaketune.isolated_bridge.subprocess.Popen',side_effect=OSError('launch failed')):
                with self.assertRaises(OSError):p.run(str(f))
            self.assertTrue(p._log.closed);self.assertIsNone(p._process)
    def test_timeout_stops_only_worker_and_closes_log(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.setup_process(td);p._log=open(Path(td)/'log','wb');p._process=Mock();p._process.poll.return_value=None
            with self.assertRaises(TimeoutError):p.wait_for_completion()
            p._process.kill.assert_called_once();p._process.wait.assert_called_once();self.assertTrue(p._log.closed)
    def test_reactor_error_also_cleans_up(self):
        with tempfile.TemporaryDirectory() as td:
            p=self.setup_process(td);p._timeout=10;p._log=open(Path(td)/'log','wb');p._process=Mock();p._process.poll.return_value=None
            p._reactor=Mock();p._reactor.monotonic.return_value=0;p._reactor.pause.side_effect=RuntimeError('shutdown')
            with self.assertRaises(RuntimeError):p.wait_for_completion()
            p._process.kill.assert_called_once();self.assertTrue(p._log.closed)
    def test_isolated_environment_removes_python_home_and_path(self):
        from shaketune.isolated_runtime import analysis_environment
        with patch.dict(os.environ,{'PYTHONPATH':'foreign','PYTHONHOME':'foreign'}):env=analysis_environment()
        self.assertNotIn('PYTHONPATH',env);self.assertNotIn('PYTHONHOME',env);self.assertEqual(env['PYTHONNOUSERSITE'],'1')

if __name__=='__main__':unittest.main()
