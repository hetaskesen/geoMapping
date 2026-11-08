import json
from pathlib import Path
import numpy as np
# Generalized outline traced from the Kurdish-inhabited shading of the 1992 CIA
# reference map. Pixel controls use named cities; this is not a surveyed boundary.
controls=[(619,188,44.514,40.187),(650,74,44.827,41.715),(945,184,49.867,40.409),
(438,216,41.276,39.905),(291,303,39.223,38.674),(355,363,40.218,37.914),
(578,511,44.009,36.191),(749,350,46.291,38.080),(623,725,44.366,33.315),(154,730,36.276,33.513),
(490,150,43.097,40.601)]
def basis(x,y):
 x,y=x/1000,y/1000
 return [1,x,y,x*y,x*x,y*y]
A=np.array([basis(x,y) for x,y,_,_ in controls]);B=np.array([[lon,lat] for _,_,lon,lat in controls]);coef=np.linalg.lstsq(A,B,rcond=None)[0]
# Clockwise around the main contiguous shaded region; satellite settlements are
# not invented or joined into a larger polygon.
pixels=[(230,446),(238,410),(246,373),(248,342),(236,316),(245,294),(255,265),(276,250),(296,238),(311,228),
(332,236),(354,239),(380,227),(405,216),(430,212),(458,201),(481,188),(496,168),(511,153),(526,120),
(543,119),(553,147),(563,174),(587,189),(599,215),(606,245),(625,262),(646,278),(655,305),(650,330),
(655,350),(667,376),(676,400),(678,424),(682,443),(709,459),(729,484),(748,495),(770,505),(789,523),
(811,544),(834,562),(847,588),(856,610),(858,631),(851,659),(837,685),(814,694),(792,686),(772,671),
(754,652),(730,633),(718,607),(699,590),(681,580),(657,565),(631,549),(617,526),(600,508),(578,503),
(555,497),(534,485),(520,468),(498,465),(478,464),(458,466),(438,478),(413,490),(394,492),(378,477),
(362,453),(346,437),(329,431),(314,444),(292,452),(271,452),(252,451),(230,446)]
ring=[np.array(basis(x,y))@coef for x,y in pixels]
coords=[[round(float(v),4) for v in xy] for xy in ring]
data={'type':'FeatureCollection','features':[{'type':'Feature','properties':{'name':'Kurdistan','description':'Generalized Kurdish-inhabited region from a 1992 reference; approximate cultural geography, not a current administrative boundary.','source':'CIA, Kurdish-inhabited area (1992)','source_url':'https://commons.wikimedia.org/wiki/File:Kurdish-inhabited_area_by_CIA_(1992)_box_inset_removed.jpg','license':'Public domain (U.S. government source)','method':'Generalized hand trace of the main shaded area, georeferenced using named cities. Excludes detached settlement areas.'},'geometry':{'type':'Polygon','coordinates':[coords]}}]}
(Path(__file__).resolve().parents[1] / 'src/data/kurdistan-outline.json').write_text(json.dumps(data,separators=(',',':'))+'\n')
print('Outline vertices:',len(coords))
print('Bounds:',np.min(ring,axis=0).round(2).tolist(),np.max(ring,axis=0).round(2).tolist())
