#!/usr/bin/env python3
"""MPRIS listener and per-track lyric loader. UI lifecycle never owns requests."""
import argparse
import concurrent.futures
import fcntl
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

LOG = logging.getLogger('ZEK-lyric')
PLAYER = 'org.mpris.MediaPlayer2.Player'
PROPS = 'org.freedesktop.DBus.Properties'
OBJECT = '/org/mpris/MediaPlayer2'
PREFIX = 'org.mpris.MediaPlayer2.'
LIMIT = 512 * 1024


def unpack(value):
    if hasattr(value, 'unpack'):
        return unpack(value.unpack())
    if isinstance(value, dict):
        return {key: unpack(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [unpack(item) for item in value]
    return value


def identity(p):
    if not p:
        return None
    return (p['busName'], p.get('owner', ''), p.get('trackId', ''), p.get('title', ''),
            tuple(p.get('artists', [])), p.get('url', ''))


def normalize(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(text or '')).casefold() if c.isalnum())


def synced(raw):
    return isinstance(raw, str) and len(raw.encode('utf-8')) <= 256*1024 and re.search(r'\[\d+:\d+(?:\.\d+)?\]', raw)


def candidate(items, track, require_lyrics=True):
    """SPlayer-inspired candidate scoring; reject unrelated artists/versions."""
    name = normalize(track.get('title'))
    artists = {normalize(a) for a in track.get('artists', [])} - {''}
    duration = track.get('lengthMs', 0) / 1000
    best, best_score = None, -1
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or (require_lyrics and not synced(item.get('syncedLyrics'))):
            continue
        other = normalize(item.get('trackName'))
        if not name or not other:
            continue
        exact = name == other
        if not exact and not (min(len(name), len(other))/max(len(name), len(other)) >= .6 and (name in other or other in name)):
            continue
        parts = {normalize(a) for a in re.split(r'[,/、&;，|·・]+', str(item.get('artistName') or ''))}
        artist_match = bool(artists & parts) or normalize(item.get('artistName')) == ''.join(normalize(a) for a in track.get('artists', []))
        if artists and not artist_match:
            continue
        try:
            difference = abs(float(item.get('duration') or 0)-duration) if duration and item.get('duration') else None
        except (TypeError, ValueError):
            continue
        if difference is not None and difference > 20:
            continue
        if not exact and not artist_match and (difference is None or difference > 5):
            continue
        score = (10 if exact else 4) + (5 if artist_match else 0) + (3 if difference is not None and difference <= 5 else 0)
        score += 2 if normalize(track.get('album')) and normalize(item.get('albumName')) == normalize(track.get('album')) else 0
        if score > best_score:
            best, best_score = item, score
    return best


class LyricsSource:
    def get(self, endpoint, params, cancel):
        if cancel.is_set():
            return None
        url = 'https://lrclib.net/api/' + endpoint + '?' + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': 'ZEK-lyric/1.1.2'})
        with urllib.request.urlopen(request, timeout=5) as response:
            body = response.read(LIMIT+1)
        if len(body) > LIMIT:
            raise ValueError('歌词响应过大')
        return json.loads(body)

    def netease_request(self, endpoint, params, cancel):
        if cancel.is_set():
            return None
        request = urllib.request.Request('https://music.163.com/api/' + endpoint,
            data=urllib.parse.urlencode(params).encode('utf-8'),
            headers={'Content-Type': 'application/x-www-form-urlencoded',
                     'Referer': 'https://music.163.com/', 'User-Agent': 'Mozilla/5.0'}, method='POST')
        with urllib.request.urlopen(request, timeout=5) as response:
            body = response.read(LIMIT+1)
        if len(body) > LIMIT:
            raise ValueError('网易云响应过大')
        data = json.loads(body)
        if not isinstance(data, dict) or data.get('code') != 200:
            code = data.get('code') if isinstance(data, dict) else 'invalid'
            raise ValueError(f'网易云返回错误码 {code}')
        return data

    def netease(self, track, cancel):
        data = self.netease_request('search/get', {
            's': ' '.join([track['title'], *track['artists']]), 'type': 1, 'limit': 20, 'offset': 0}, cancel)
        if cancel.is_set():
            return '', '已切歌', ''
        result = data.get('result') if isinstance(data, dict) else None
        songs = result.get('songs', []) if isinstance(result, dict) else []
        if not isinstance(songs, list):
            raise ValueError('网易云搜索响应无效')
        candidates = []
        for song in songs:
            if not isinstance(song, dict):
                continue
            song_id = str(song.get('id', ''))
            if not song_id.isdigit():
                continue
            artists = song.get('artists', song.get('ar', []))
            album = song.get('album', song.get('al', {}))
            try:
                duration = float(song.get('duration', song.get('dt', 0)) or 0)/1000
            except (TypeError, ValueError):
                continue
            candidates.append({'id': song_id, 'trackName': song.get('name', ''),
                'artistName': ' / '.join(a.get('name', '') for a in artists if isinstance(a, dict)) if isinstance(artists, list) else '',
                'albumName': album.get('name', '') if isinstance(album, dict) else '', 'duration': duration})
        best = candidate(candidates, track, require_lyrics=False)
        LOG.info('netease search results=%s matched_id=%s', len(candidates), best and best['id'])
        if not best:
            return '', '网易云未找到匹配歌曲', ''
        data = self.netease_request('song/lyric', {'id': best['id'], 'lv': -1, 'kv': -1, 'tv': -1, 'rv': -1}, cancel)
        if cancel.is_set():
            return '', '已切歌', ''
        lrc = data.get('lrc') if isinstance(data, dict) else None
        raw = lrc.get('lyric') if isinstance(lrc, dict) else None
        if synced(raw):
            LOG.info('netease synced lyrics found id=%s', best['id'])
            translation = data.get('tlyric', {})
            translated = translation.get('lyric', '') if isinstance(translation, dict) else ''
            return raw, '网易云', translated if synced(translated) else ''
        return '', '网易云没有此曲的同步歌词', ''

    def __call__(self, track, config, cancel):
        explicit = config.get('file', '')
        safe = lambda s: re.sub(r'[/\\:*?"<>|\x00-\x1f]', '_', s)
        directory = Path(config.get('dir') or '~/Music/Lyrics').expanduser()
        paths = [Path(explicit).expanduser()] if explicit else [
            directory / (safe(', '.join(track['artists'])+' - '+track['title'])+'.lrc'),
            directory / (safe(track['title'])+'.lrc')]
        for path in paths:
            if cancel.is_set():
                return '', '已切歌', ''
            try:
                with path.open('rb') as stream:
                    data = stream.read(256*1024+1).decode('utf-8-sig')
                if synced(data):
                    translated = ''
                    companion = path.with_suffix('.zh.lrc')
                    if companion != path:
                        try:
                            with companion.open('rb') as stream:
                                content = stream.read(256*1024+1).decode('utf-8-sig')
                            if synced(content):
                                translated = content
                        except (OSError, UnicodeError):
                            pass
                    return data, '本地 LRC', translated
            except (OSError, UnicodeError):
                pass
        if explicit:
            return '', '指定 LRC 不可读或没有同步时间轴', ''
        if not config.get('online', True):
            return '', '在线歌词已关闭', ''
        if not track['title']:
            return '', '播放器尚未提供歌名', ''
        query = {'track_name': track['title'], 'artist_name': ', '.join(track['artists'])}
        exact = dict(query)
        if track.get('album'):
            exact['album_name'] = track['album']
        if track.get('lengthMs', 0) > 0:
            exact['duration'] = track['lengthMs']/1000
        failures = []
        successful_search = False
        # Exact -> structured search -> free query. Each song starts from step one.
        queries = [('get', exact), ('search', query), ('search', {'q': ' '.join([track['title'], *track['artists']])})]
        for endpoint, params in queries:
            if cancel.is_set():
                return '', '已切歌', ''
            try:
                data = self.get(endpoint, params, cancel)
                if endpoint == 'get' and isinstance(data, dict):
                    if synced(data.get('syncedLyrics')):
                        return data['syncedLyrics'], 'LRCLIB', ''
                    if data.get('instrumental'):
                        return '', '纯音乐', ''
                elif endpoint == 'search' and isinstance(data, list):
                    successful_search = True
                    matched = candidate(data, track)
                    LOG.info('lyric search results=%s matched=%s', len(data), bool(matched))
                    if matched:
                        return matched['syncedLyrics'], 'LRCLIB', ''
                else:
                    raise ValueError('unexpected lyric response shape')
            except urllib.error.HTTPError as exc:
                if endpoint == 'get' and exc.code == 404:
                    LOG.info('lyric exact lookup: not found; continuing search')
                else:
                    failures.append(('http', exc.code))
                    LOG.info('lyric lookup %s HTTP %s', endpoint, exc.code)
                exc.close()
            except ValueError as exc:
                failures.append(('response', str(exc)))
                LOG.info('lyric lookup %s invalid response: %s', endpoint, exc)
            except OSError as exc:
                failures.append(('network', str(exc)))
                LOG.info('lyric lookup %s connection failed: %s', endpoint, exc)
        if successful_search or not failures:
            note = 'LRCLIB 未找到此曲的同步歌词'
            if successful_search and failures:
                note = 'LRCLIB 无匹配 · 部分查询失败'
        else:
            kind, detail = failures[-1]
            if kind == 'http':
                note = f'LRCLIB HTTP {detail}'
            elif kind == 'response':
                note = 'LRCLIB 返回了无效数据'
            else:
                note = 'LRCLIB 连接失败'
        if cancel.is_set():
            return '', '已切歌', ''
        LOG.info('LRCLIB unavailable or no synced lyrics; trying netease')
        try:
            raw, netease_note, translated = self.netease(track, cancel)
            if cancel.is_set():
                return '', '已切歌', ''
            if raw:
                return raw, netease_note, translated
        except urllib.error.HTTPError as exc:
            netease_note = f'网易云 HTTP {exc.code}'
            LOG.info('netease lookup HTTP %s', exc.code)
            exc.close()
        except ValueError as exc:
            netease_note = '网易云响应无效或接口不可用'
            LOG.info('netease lookup invalid response: %s', exc)
        except OSError as exc:
            netease_note = '网易云连接失败'
            LOG.info('netease lookup connection failed: %s', exc)
        return '', note + '；' + netease_note, ''



class Loader:
    """One generation per song. Cancellation is checked before AND after network I/O."""
    def __init__(self, source, dispatch, clock=time.monotonic):
        self.source, self.dispatch, self.clock = source, dispatch, clock
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        self.key, self.generation, self.cancel, self.future = None, 0, threading.Event(), None
        self.raw, self.translation, self.message, self.phase, self.retry_at = '', '', '等待播放器', 'idle', 0
        self.config, self.track, self.cache = {}, None, {}

    def select(self, track, config):
        key = (identity(track), json.dumps(config, sort_keys=True, ensure_ascii=False))
        if key != self.key:
            self.key = key
            self.generation += 1
            self.cancel.set()
            if self.future:
                self.future.cancel()
            self.cancel = threading.Event()
            self.track, self.config = track, dict(config)
            self.raw, self.translation, self.retry_at = '', '', 0
            self.phase = 'waiting' if track else 'idle'
            self.message = '正在读取歌词…' if track else '等待播放器'
            LOG.info('track generation=%s title=%r bus=%s', self.generation, track and track['title'], track and track['busName'])
        if track and self.phase in ('waiting', 'error') and self.clock() >= self.retry_at:
            self.start()

    def start(self):
        generation, cancel = self.generation, self.cancel
        # A cache entry belongs to the entire track+configuration, never the previous song.
        cached = self.cache.get(self.key)
        if cached and self.clock()-cached[0] < 1800 and not self.config.get('file'):
            self.raw, self.translation, self.message, self.phase = cached[1], cached[2], '', 'ready'
            return
        self.phase = 'loading'
        self.future = self.pool.submit(self.source, dict(self.track), dict(self.config), cancel)
        def done(future):
            if future.cancelled() or cancel.is_set():
                return
            try:
                result = future.result()
                raw, message = result[:2]
                translation = result[2] if len(result) > 2 else ''
            except Exception as exc:
                LOG.exception('lyric request failed')
                raw, message, translation = '', '歌词读取失败，稍后重试', ''
            self.dispatch(lambda: self.commit(generation, raw, message, translation))
        self.future.add_done_callback(done)

    def commit(self, generation, raw, message, translation=''):
        if generation != self.generation:
            return False
        self.raw, self.translation, self.message = raw, translation if raw else '', '' if raw else message
        self.phase, self.retry_at = ('ready' if raw else 'error'), self.clock()+30
        if raw:
            self.cache[self.key] = (self.clock(), raw, self.translation)
            while len(self.cache) > 8:
                del self.cache[next(iter(self.cache))]
        LOG.info('lyric generation=%s phase=%s', generation, self.phase)
        return False

    def close(self):
        self.cancel.set()
        self.pool.shutdown(wait=False, cancel_futures=True)


def write_snapshot(directory, data):
    temp = directory / 'snapshot.tmp'
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, directory / 'snapshot.json')


class MprisListener:
    def __init__(self, directory):
        from gi.repository import Gio, GLib
        self.Gio, self.GLib, self.directory = Gio, GLib, directory
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.connect('closed', lambda *args: self.loop.quit())
        self.players, self.epochs = {}, {}
        self.config = json.loads((directory/'control.json').read_text())
        self.active, self.seq, self.serial, self.last_refresh = None, 0, 0, 0
        self.loader = Loader(LyricsSource(), GLib.idle_add)
        self.bus.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus', 'NameOwnerChanged',
            '/org/freedesktop/DBus', None, Gio.DBusSignalFlags.NONE, self.owner_changed)
        self.bus.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
            'ListNames', None, None, Gio.DBusCallFlags.NONE, 3000, None, self.listed)
        GLib.timeout_add(250, self.tick)

    def listed(self, bus, result, *unused):
        try:
            for name in unpack(bus.call_finish(result))[0]:
                if name.startswith(PREFIX):
                    self.add(name)
        except Exception:
            LOG.exception('cannot enumerate MPRIS players')

    def owner_changed(self, bus, sender, path, interface, signal, params, *unused):
        name, old, new = unpack(params)
        if name.startswith(PREFIX):
            self.epochs[name] = self.epochs.get(name, 0)+1
            self.players.pop(name, None)
            if new:
                self.add(name)
            self.select()

    def add(self, name):
        epoch = self.epochs.get(name, 0)
        def ready(source, result, *unused):
            try:
                proxy = self.Gio.DBusProxy.new_for_bus_finish(result)
                if self.epochs.get(name, 0) != epoch or not proxy.get_name_owner():
                    return
                self.players[name] = {'proxy': proxy, 'sampled': time.monotonic(), 'position': 0, 'seq': 0, 'data': {}}
                proxy.connect('g-properties-changed', lambda p, changed, invalid: self.changed(name, unpack(changed), invalid))
                proxy.connect('g-signal', lambda p, sender, signal, params: self.seeked(name, signal, unpack(params)))
                self.changed(name, {k: unpack(proxy.get_cached_property(k)) for k in proxy.get_cached_property_names()}, [])
            except Exception:
                LOG.exception('cannot attach MPRIS player %s', name)
        self.Gio.DBusProxy.new_for_bus(self.Gio.BusType.SESSION, self.Gio.DBusProxyFlags.DO_NOT_AUTO_START | self.Gio.DBusProxyFlags.GET_INVALIDATED_PROPERTIES,
            None, name, OBJECT, PLAYER, None, ready)

    def position(self, item):
        data = item['data']
        elapsed = (time.monotonic()-item['sampled'])*1000 if data.get('status') == 'Playing' else 0
        return max(0, item['position']+elapsed*data.get('rate', 1))

    def changed(self, name, changed, invalid):
        item = self.players.get(name)
        if not item:
            return
        proxy, old = item['proxy'], item['data']
        get = lambda key, default: unpack(proxy.get_cached_property(key)) if proxy.get_cached_property(key) is not None else default
        metadata = get('Metadata', {})
        artists = metadata.get('xesam:artist', [])
        if isinstance(artists, str):
            artists = [artists]
        data = {'busName': name, 'owner': proxy.get_name_owner() or '', 'trackId': str(metadata.get('mpris:trackid', '')),
            'title': metadata.get('xesam:title', ''), 'artists': artists, 'album': metadata.get('xesam:album', ''),
            'url': metadata.get('xesam:url', ''), 'lengthMs': metadata.get('mpris:length', 0)/1000,
            'status': get('PlaybackStatus', 'Stopped'), 'rate': get('Rate', 1)}
        switched = identity(old) != identity(data) if old else True
        position = 0 if switched else self.position(item)
        if 'Position' in changed:
            position = changed['Position']/1000
        item.update(data=data, position=position, sampled=time.monotonic())
        if switched or old.get('status') != data['status']:
            self.seq += 1
            item['seq'] = self.seq
        self.select()
        if switched:
            self.refresh_position(name)

    def seeked(self, name, signal, params):
        if signal == 'Seeked' and name in self.players:
            self.players[name].update(position=params[0]/1000, sampled=time.monotonic())

    def refresh_position(self, name):
        item = self.players.get(name)
        if not item or item.get('refreshing'):
            return
        item['refreshing'] = True
        key, anchor = identity(item['data']), item['sampled']
        def finish(bus, result, *unused):
            item['refreshing'] = False
            try:
                value = unpack(bus.call_finish(result))[0]
                if self.players.get(name) is item and identity(item['data']) == key and item['sampled'] == anchor:
                    item.update(position=value/1000, sampled=time.monotonic())
            except Exception:
                pass
        self.bus.call(item['data']['owner'], OBJECT, PROPS, 'Get', self.GLib.Variant('(ss)', (PLAYER, 'Position')),
            None, self.Gio.DBusCallFlags.NONE, 2000, None, finish)

    def select(self):
        usable = [(name, p) for name, p in self.players.items() if p['data'].get('title')]
        playing = [(name, p) for name, p in usable if p['data'].get('status') == 'Playing']
        choices = playing or usable
        self.active = max(choices, key=lambda pair: (pair[1]['seq'], pair[0] == self.active))[0] if choices else None
        item = self.players.get(self.active)
        self.loader.select(dict(item['data']) if item else None, self.config)

    def tick(self):
        try:
            control = self.directory/'control.json'
            if time.time()-control.stat().st_mtime > 15:
                self.loop.quit()
                return False
            try:
                config = json.loads(control.read_text())
                self.config = {key: config.get(key, default) for key, default in [('online', True), ('dir', '~/Music/Lyrics'), ('file', '')]}
            except (ValueError, OSError):
                pass
            self.select()
            now = time.monotonic()
            item = self.players.get(self.active)
            player = None
            if item:
                player = dict(item['data'], positionMs=self.position(item))
                if now-self.last_refresh >= 1:
                    self.last_refresh = now
                    self.refresh_position(self.active)
            self.serial += 1
            write_snapshot(self.directory, {'serial': self.serial, 'revision': self.loader.generation,
                'player': player, 'raw': self.loader.raw, 'translation': self.loader.translation, 'phase': self.loader.phase, 'message': self.loader.message})
        except Exception:
            LOG.exception('MPRIS tick failed')
        return True

    def run(self):
        try:
            self.loop.run()
        finally:
            self.loader.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--daemon', action='store_true')
    args = parser.parse_args()
    args.state_dir.mkdir(parents=True, exist_ok=True)
    lock = (args.state_dir/'backend.lock').open('w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    if args.daemon:
        if os.fork():
            return
        os.setsid()
        fd = os.open(os.devnull, os.O_RDWR)
        for dest in (0, 1, 2):
            os.dup2(fd, dest)
        if fd > 2:
            os.close(fd)
    handler = RotatingFileHandler(args.state_dir/'backend.log', maxBytes=512*1024, backupCount=1)
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    try:
        MprisListener(args.state_dir).run()
    except Exception:
        LOG.exception('cannot start MPRIS backend')
        write_snapshot(args.state_dir, {'serial': time.time(), 'revision': 0, 'player': None, 'raw': '',
            'phase': 'error', 'message': 'MPRIS 监听启动失败 · 请检查 python-gobject 和会话 D-Bus'})
    finally:
        lock.close()

if __name__ == '__main__':
    main()
