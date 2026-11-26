import importlib.util
import threading
import subprocess
import shutil
import unittest
from unittest.mock import patch
from pathlib import Path

path=Path(__file__).resolve().parents[1]/'backend.py'
spec=importlib.util.spec_from_file_location('lyrics_backend',path)
backend=importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)


def track(name, bus='org.mpris.MediaPlayer2.test'):
    return dict(busName=bus,owner=':1.10',trackId='/same-id',title=name,artists=['Artist'],url='',lengthMs=20000)


class BackendTests(unittest.TestCase):
    def setUp(self):
        # LRCLIB-specific tests isolate the newly added provider from the network.
        mocked = patch.object(backend.LyricsSource, 'netease', return_value=('', '网易云未找到匹配歌曲', ''))
        mocked.start()
        self.addCleanup(mocked.stop)

    def test_twenty_tracks_and_late_completion(self):
        callbacks=[]
        ready=threading.Condition()
        def dispatch(cb):
            with ready:
                callbacks.append(cb);ready.notify_all()
        def source(p,c,cancel):
            return '[00:00]'+p['title'], 'test'
        loader=backend.Loader(source,dispatch)
        try:
            for i in range(20):
                loader.select(track(str(i)),{'online':True})
                with ready:
                    self.assertTrue(ready.wait_for(lambda: bool(callbacks),timeout=2))
                    callback=callbacks.pop(0)
                callback()
                self.assertEqual(loader.raw,'[00:00]'+str(i))
                self.assertEqual(loader.phase,'ready')
            old=loader.generation
            loader.select(track('new'),{'online':True})
            loader.commit(old,'[00:00]STALE','')
            self.assertNotIn('STALE',loader.raw)
            self.assertLessEqual(len(loader.cache),8)
        finally:
            loader.close()

    def test_blocked_old_request_does_not_block_next_track(self):
        release=threading.Event(); callbacks=[]; ready=threading.Event()
        def source(p,c,cancel):
            if p['title']=='old': release.wait(2)
            return '[00:00]'+p['title'],''
        def dispatch(cb): callbacks.append(cb);ready.set()
        loader=backend.Loader(source,dispatch)
        try:
            loader.select(track('old'),{})
            loader.select(track('new'),{})
            self.assertTrue(ready.wait(1))
            callbacks.pop(0)()
            self.assertEqual(loader.raw,'[00:00]new')
            release.set()
        finally:
            release.set();loader.close()

    def test_players_and_metadata_identify_independent_songs(self):
        self.assertNotEqual(backend.identity(track('A')),backend.identity(track('B')))
        self.assertNotEqual(backend.identity(track('A')),backend.identity(track('A','other')))
        a=track('A');b=dict(a,owner=':1.11')
        self.assertNotEqual(backend.identity(a),backend.identity(b))

    def test_candidate_normalization_and_wrong_artist(self):
        p=track('Song (Live)');p['artists']=['Artist','Guest']
        matches=[dict(trackName='Song (Live)',artistName='Other',duration=20,syncedLyrics='[00:00]wrong'),
          dict(trackName='Song - Live',artistName='Artist / Guest',duration=21,syncedLyrics='[00:00]right')]
        self.assertEqual(backend.candidate(matches,p)['syncedLyrics'],'[00:00]right')
        matches[1]['duration']=90
        self.assertIsNone(backend.candidate(matches,p))

    def test_each_song_starts_a_new_search_chain(self):
        class Fake(backend.LyricsSource):
            def __init__(self): self.calls=[]
            def get(self,endpoint,params,cancel):
                self.calls.append((endpoint,params))
                if endpoint=='get': return {'plainLyrics':'no timeline'}
                if 'q' not in params: return []
                title=params['q'].split()[0]
                return [dict(trackName=title,artistName='Artist',duration=20,syncedLyrics='[00:00]'+title)]
        source=Fake()
        for name in ['first','second','third']:
            raw,_,_=source(track(name),{'online':True,'dir':'/nonexistent'},threading.Event())
            self.assertEqual(raw,'[00:00]'+name)
        self.assertEqual([c[0] for c in source.calls],['get','search','search']*3)

    def test_cancelled_track_never_queries_online(self):
        cancel=threading.Event();cancel.set()
        class Source(backend.LyricsSource):
            def get(self,*args): raise AssertionError('cancelled request reached network')
        self.assertEqual(Source()(track('old'),{},cancel)[0],'')

    @unittest.skipUnless(shutil.which('dbus-run-session'), 'dbus-run-session is not installed')
    def test_private_dbus_continuous_tracks(self):
        result=subprocess.run(['dbus-run-session','--','python3','tests/lyrics_mpris_session.py'],
            cwd=path.parent,capture_output=True,text=True,timeout=15)
        if 'Operation not permitted' in result.stderr or 'No module named' in result.stderr and 'gi' in result.stderr:
            self.skipTest('Private D-Bus sockets / python-gobject unavailable in this environment')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_exact_404_and_empty_search_are_not_network_failure(self):
        class Source(backend.LyricsSource):
            def get(self,endpoint,params,cancel):
                if endpoint=='get':
                    raise backend.urllib.error.HTTPError('url',404,'Not Found',{},None)
                return []
        raw,message,_=Source()(track('ホシノモノリス'),{},threading.Event())
        self.assertEqual(raw,'')
        self.assertIn('未找到',message)
        self.assertNotIn('连接失败',message)

    def test_404_then_success_still_returns_lyrics(self):
        class Source(backend.LyricsSource):
            def get(self,endpoint,params,cancel):
                if endpoint=='get':
                    raise backend.urllib.error.HTTPError('url',404,'Not Found',{},None)
                return [dict(trackName='song',artistName='Artist',duration=20,syncedLyrics='[00:00]found')]
        self.assertEqual(Source()(track('song'),{},threading.Event())[0],'[00:00]found')

    def test_http_network_and_response_errors_are_distinct(self):
        cases=[(backend.urllib.error.HTTPError('url',429,'rate limited',{},None),'HTTP 429'),
               (backend.urllib.error.URLError('timed out'),'连接失败'),
               (ValueError('bad JSON'),'无效数据')]
        for failure,expected in cases:
            class Source(backend.LyricsSource):
                def get(self,*args): raise failure
            with self.subTest(expected=expected):
                self.assertIn(expected,Source()(track('song'),{},threading.Event())[1])

    def test_successful_empty_search_with_partial_network_failure(self):
        class Source(backend.LyricsSource):
            def get(self,endpoint,params,cancel):
                if endpoint=='search' and 'q' not in params: return []
                raise backend.urllib.error.URLError('offline')
        self.assertIn('部分查询失败',Source()(track('song'),{},threading.Event())[1])


class NeteaseFallbackTests(unittest.TestCase):
    class Source(backend.LyricsSource):
        def __init__(self):
            self.calls=[]
            self.lrclib=None
            self.songs=[{'id':123,'name':'song','artists':[{'name':'Artist'}],
                         'album':{'name':'Album'},'duration':20000}]
            self.lyric={'code':200,'lrc':{'lyric':'[00:00]网易云歌词'}}
        def get(self,endpoint,params,cancel):
            self.calls.append(endpoint)
            return self.lrclib if endpoint=='get' and self.lrclib else [] if endpoint=='search' else {}
        def netease_request(self,endpoint,params,cancel):
            self.calls.append((endpoint,params))
            return {'code':200,'result':{'songs':self.songs}} if endpoint=='search/get' else self.lyric

    def test_lrclib_hit_does_not_query_netease(self):
        source=self.Source();source.lrclib={'syncedLyrics':'[00:00]LRCLIB'}
        self.assertEqual(source(track('song'),{},threading.Event())[0],'[00:00]LRCLIB')
        self.assertEqual(source.calls,['get'])

    def test_fallback_search_then_fetch_by_validated_id(self):
        source=self.Source()
        source.songs.insert(0,{'id':999,'name':'song','artists':[{'name':'Other'}],'duration':20000})
        self.assertEqual(source(track('song'),{},threading.Event()),('[00:00]网易云歌词','网易云',''))
        self.assertEqual(source.calls[:3],['get','search','search'])
        self.assertEqual(source.calls[-1][1]['id'],'123')

    def test_wrong_duration_or_artist_never_fetches_lyrics(self):
        for change in [{'duration':90000},{'artists':[{'name':'Other'}]}]:
            source=self.Source();source.songs[0].update(change)
            self.assertEqual(source(track('song'),{},threading.Event())[0],'')
            self.assertEqual(len(source.calls),4)

    def test_missing_and_plain_lyrics_are_not_success(self):
        for data in [{'code':200,'nolyric':True},{'code':200,'lrc':{'lyric':'plain text'}}]:
            source=self.Source();source.lyric=data
            raw,note,_=source(track('song'),{},threading.Event())
            self.assertFalse(raw)
            self.assertIn('没有此曲的同步歌词',note)

    def test_cancel_after_search_prevents_by_id_request(self):
        source=self.Source();cancel=threading.Event();original=source.netease_request
        def request(*args):
            data=original(*args);cancel.set();return data
        source.netease_request=request
        self.assertEqual(source(track('song'),{},cancel)[0],'')
        self.assertEqual(len(source.calls),4)

    def test_offline_mode_never_queries_any_provider(self):
        source=self.Source()
        source(track('song'),{'online':False},threading.Event())
        self.assertEqual(source.calls,[])

    def test_each_track_searches_netease_again(self):
        source=self.Source()
        for index in range(5):
            name='song'+str(index)
            source.songs[0].update(id=100+index,name=name)
            source.lyric={'code':200,'lrc':{'lyric':'[00:00]'+name}}
            self.assertEqual(source(track(name),{},threading.Event())[0],'[00:00]'+name)
        ids=[params['id'] for entry in source.calls if isinstance(entry,tuple) for endpoint,params in [entry] if endpoint=='song/lyric']
        self.assertEqual(ids,['100','101','102','103','104'])

    def test_netease_error_does_not_claim_no_match(self):
        source=self.Source()
        def fail(*args): raise backend.urllib.error.URLError('timeout')
        source.netease_request=fail
        self.assertIn('网易云连接失败',source(track('song'),{},threading.Event())[1])

    def test_post_form_contract_and_response_validation(self):
        import io
        import json
        with patch.object(backend.urllib.request,'urlopen',return_value=io.BytesIO(json.dumps({'code':200,'result':{}}).encode())) as request:
            backend.LyricsSource().netease_request('search/get',{'s':'歌名 歌手','type':1},threading.Event())
            req=request.call_args.args[0]
            self.assertEqual(req.get_method(),'POST')
            self.assertEqual(req.full_url,'https://music.163.com/api/search/get')
            self.assertEqual(backend.urllib.parse.parse_qs(req.data.decode())['s'],['歌名 歌手'])
        with patch.object(backend.urllib.request,'urlopen',return_value=io.BytesIO(b'{"code":403}')):
            with self.assertRaises(ValueError):
                backend.LyricsSource().netease_request('search/get',{},threading.Event())

    def test_netease_translation_stays_separate(self):
        source=self.Source()
        source.lyric['tlyric']={'lyric':'[00:00]中文译词'}
        raw,origin,translation=source(track('song'),{},threading.Event())
        self.assertEqual(raw,'[00:00]网易云歌词')
        self.assertEqual(translation,'[00:00]中文译词')
        source.lyric['tlyric']={'lyric':'no timing'}
        self.assertEqual(source(track('song'),{},threading.Event())[2],'')

    def test_local_translation_companion(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            original=Path(directory)/'song.lrc'
            original.write_text('[00:00]Original',encoding='utf-8')
            original.with_suffix('.zh.lrc').write_text('[00:00]中文',encoding='utf-8')
            result=backend.LyricsSource()(track('song'),{'file':str(original),'online':False},threading.Event())
            self.assertEqual(result,('[00:00]Original','本地 LRC','[00:00]中文'))

    def test_translation_cache_and_stale_commit(self):
        loader=backend.Loader(lambda *args: ('','',''), lambda cb: None)
        try:
            loader.key=('A','config');loader.generation=1
            loader.commit(1,'[00:00]A','','[00:00]译文A')
            self.assertEqual(loader.cache[loader.key][2],'[00:00]译文A')
            loader.generation=2
            loader.commit(2,'[00:00]B','','')
            loader.commit(1,'[00:00]A','','[00:00]旧译文')
            self.assertEqual(loader.translation,'')
            loader.start()
            self.assertEqual(loader.translation,'')
        finally:
            loader.close()
