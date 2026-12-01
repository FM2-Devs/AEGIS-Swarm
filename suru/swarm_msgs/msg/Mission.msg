# Görev: bir İHA'ya bölge ve sabit rota atar. Koordinatlar yerel ENU'dur (orijin alanın merkezi, x doğu, y kuzey), birim
# metredir.

string mission_id           # ortak görev kimliği, tarama başlatma mesajındaki kimlikle eşleşir
uint8 vehicle_id            # atanan İHA (1, 2, 3)
string region_id            # atanan bölgenin kimliği (örn. B1)

# Bölge dikdörtgeni (yerel ENU, m)
float64 region_x_min
float64 region_x_max
float64 region_y_min
float64 region_y_max

# Rota: sabit rota, irtifa yerden 30 m sabit
geometry_msgs/Point[] waypoints   # yatay rota noktaları (x doğu, y kuzey), z = rota irtifası (m)
float32 altitude_m               # görev irtifası (30 m sabit)
float32 speed_ms                 # rota hızı (m/s)
