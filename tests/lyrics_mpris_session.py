"""Run under dbus-run-session: emit actual MPRIS signals for 12 distinct tracks."""
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.test_lyrics_backend import backend
from gi.repository import Gio, GLib

xml='''<node><interface name="org.mpris.MediaPlayer2.Player">
<property name="Metadata" type="a{sv}" access="read"/>
<property name="PlaybackStatus" type="s" access="read"/>
<property name="Position" type="x" access="read"/>
<property name="Rate" type="d" access="read"/>
<signal name="Seeked"><arg type="x"/></signal>
</interface></node>'''
bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
bus.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','RequestName',
 GLib.Variant('(su)',('org.mpris.MediaPlayer2.LyricsFixture',0)),None,Gio.DBusCallFlags.NONE,2000,None)
index=0

def metadata():
 return {'mpris:trackid':GLib.Variant('o','/same'), 'xesam:title':GLib.Variant('s','song-'+str(index)),
  'xesam:artist':GLib.Variant('as',['Fixture']),'mpris:length':GLib.Variant('x',20000000)}

def get_property(connection,sender,path,interface,name):
 return {'Metadata':GLib.Variant('a{sv}',metadata()),'PlaybackStatus':GLib.Variant('s','Playing'),
  'Position':GLib.Variant('x',0),'Rate':GLib.Variant('d',1.0)}[name]

bus.register_object(backend.OBJECT,Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0],None,get_property,None)
backend.LyricsSource=lambda: (lambda track,config,cancel: ('[00:00]'+track['title'],'fixture'))
with tempfile.TemporaryDirectory() as directory:
 directory=Path(directory); control=directory/'control.json';control.write_text('{}')
 listener=backend.MprisListener(directory)
 success=[]
 def inspect():
  global index
  control.touch()
  try:
   data=json.loads((directory/'snapshot.json').read_text())
  except (FileNotFoundError,ValueError):
   return True
  if data['raw'] != '[00:00]song-'+str(index): return True
  index+=1
  if index==12:
   success.append(True);listener.loop.quit();return False
  bus.emit_signal(None,backend.OBJECT,backend.PROPS,'PropertiesChanged',
   GLib.Variant('(sa{sv}as)',(backend.PLAYER,{'Metadata':GLib.Variant('a{sv}',metadata())},[])))
  return True
 GLib.timeout_add(50,inspect)
 GLib.timeout_add_seconds(8,lambda: (listener.loop.quit(),False)[1])
 listener.run()
 assert success, f'actual D-Bus stopped at track {index}'
 print('actual MPRIS PropertiesChanged: 12 consecutive tracks OK')
