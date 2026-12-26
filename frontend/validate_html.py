with open('index.html', 'r') as f:
    content = f.read()

checks = [
    ('<!DOCTYPE html>', 'DOCTYPE declaration'),
    ('<title>GIS Smart Waste Route Optimizer', 'Title'),
    ('leaflet@1.9.4', 'Leaflet CSS CDN'),
    ('leaflet@1.9.4/dist/leaflet.js', 'Leaflet JS CDN'),
    ('L.map', 'Leaflet map initialization'),
    ('API = ', 'API base URL'),
    ('setMapMode', 'Map mode function'),
    ('runOptimization', 'Optimize function'),
    ('startLiveTracker', 'Live tracker function'),
    ('submitCitizenStatus', 'Citizen status function'),
    ('toggleCutoff', 'Cutoff toggle function'),
    ('clearAllPins', 'Clear pins function'),
    ('proximityAlerts', 'Proximity alerts div'),
    ('kpiSection', 'KPI section'),
    ('routesList', 'Routes list'),
    ('houseList', 'House list'),
    ('citizenHouseSelect', 'Citizen house select'),
    ('trackerStatus', 'Tracker status'),
]

all_pass = True
for pattern, desc in checks:
    found = pattern in content
    status = 'PASS' if found else 'FAIL'
    if not found:
        all_pass = False
    print(f'  [{status}] {desc}')

print()
print('File size:', len(content), 'characters')
print('Overall:', 'ALL CHECKS PASSED' if all_pass else 'SOME CHECKS FAILED')