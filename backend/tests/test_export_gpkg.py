"""Explicit synthetic geometry fixture only; real exported results are verified via browser."""
from contextlib import closing
import json,sqlite3
from pathlib import Path
import geopandas as gpd
import pytest
from scripts.convert_export_gpkg import convert

def test_split_projected_output_layers_and_overwrite_guard(tmp_path,monkeypatch):
    # Negative control: the SQLite Connection context manages transactions but does NOT close.
    import os
    tracked=[]
    actual_connect=sqlite3.connect
    class TrackedConnection(sqlite3.Connection):
        closed=False
        def close(self):
            self.closed=True
            return super().close()
    def tracked_connect(*args,**kwargs):
        kwargs['factory']=TrackedConnection
        connection=actual_connect(*args,**kwargs);tracked.append(connection);return connection
    with tracked_connect(':memory:') as negative:
        negative.execute('select 1').fetchone()
    assert not negative.closed
    negative.close()
    replace=os.replace
    def windows_handle_guard(src,dst):
        # Simulate the stricter Windows rename precondition on Linux; actual Windows CI also executes this.
        assert all(c.closed for c in tracked), 'SQLite connection still owns a file handle at atomic publish'
        return replace(src,dst)
    monkeypatch.setattr(sqlite3,'connect',tracked_connect)
    monkeypatch.setattr(os,'replace',windows_handle_guard)
    # This tiny hand fixture is intentionally not an actual city or population.
    g={'type':'FeatureCollection','metadata':{'format':'gis-emergency-routing-geojson/1','coordinate_reference':{'geometry':'OGC:CRS84 (longitude, latitude)','analysis':'EPSG:32648'},'scope':'synthetic fixture only'},'features':[
        {'type':'Feature','properties':{'analysis_layer':'planned_route','details':[1,2]},'geometry':{'type':'LineString','coordinates':[[103.6,31.0],[103.601,31.001]]}},
        {'type':'Feature','properties':{'analysis_layer':'selected_facilities','name':'fixture'},'geometry':{'type':'Point','coordinates':[103.6,31.0]}}
    ]}
    source=tmp_path/'source.geojson';source.write_text(json.dumps(g), encoding='utf-8');p=tmp_path/'out.gpkg';r=convert(source,p)
    assert r['layers']=={'planned_route':1,'selected_facilities':1}
    assert len(tracked)>=2 and all(c.closed for c in tracked)
    assert all(gpd.read_file(p,layer=key).crs.to_epsg()==32648 for key in r['layers'])
    with closing(sqlite3.connect(p)) as c, c:assert c.execute('select count(*) from gis_analysis_metadata').fetchone()[0]>=4
    with pytest.raises(FileExistsError):convert(source,p)
    g['features'][0]['properties']['analysis_layer']='../outside';source.write_text(json.dumps(g), encoding='utf-8')
    with pytest.raises(ValueError):convert(source,tmp_path/'invalid.gpkg')
    assert not (tmp_path/'invalid.gpkg').exists()
