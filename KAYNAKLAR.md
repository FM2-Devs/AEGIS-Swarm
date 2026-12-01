# Kaynaklar

AEGIS, aşağıdaki açık kaynak yazılımlara ve açık lisanslı varlıklara dayanır. Sürümler [`kurulum/surumler/versions.env`](kurulum/surumler/versions.env) dosyasında kilitlidir. Bu depodaki kodun lisansı [GNU AGPL-3.0](LICENSE) lisansıdır. Aşağıdaki bileşenler kendi lisanslarıyla kullanılır.

## Yazılım

| Bileşen | Sürüm | Kullanım | Lisans |
|---|---|---|---|
| [PX4 Autopilot](https://github.com/PX4/PX4-Autopilot) (SITL) | v1.16.0 | Uçuş denetleyicisi simülasyonu | BSD-3-Clause |
| [Gazebo](https://gazebosim.org) (Harmonic) | sim 8, transport 13, msgs 10 | Fizik ve görüntü simülasyonu | Apache-2.0 |
| [ROS 2](https://docs.ros.org/en/jazzy/) (Jazzy) | Jazzy | İHA ve yer istasyonu haberleşmesi | Apache-2.0 |
| [MAVSDK-Python](https://github.com/mavlink/MAVSDK-Python) | 3.17.4 | PX4 ile haberleşme | BSD-3-Clause |
| [Ultralytics](https://github.com/ultralytics/ultralytics) | 8.4.210 | YOLO26L eğitimi ve çıkarımı | AGPL-3.0 |
| [PyTorch](https://pytorch.org) ve torchvision | 2.15.0 ve 0.29.2 (CUDA cu132) | Model eğitimi ve çıkarım | BSD-3-Clause |
| [ONNX Runtime](https://onnxruntime.ai), [ONNX](https://onnx.ai) | 1.31.1 ve 1.23.2 | Yalnız yapı uyumu denetimi | MIT ve Apache-2.0 |
| [NumPy](https://numpy.org), [SciPy](https://scipy.org) | 2.5.4 ve 1.18.1 | Sayısal hesap ve istatistik | BSD-3-Clause |

Tam Python bağımlılık listesi: [`kurulum/surumler/python-requirements.lock.txt`](kurulum/surumler/python-requirements.lock.txt). Her bileşenin lisansı kendi deposunda geçerlidir. Yukarıdaki sütun başlıca lisansı gösterir.

## Model

Eğitim, Ultralytics'in ön eğitimli **YOLO26L** ağırlığından başlatıldı ve yalnız Gazebo görüntüleriyle sürdürüldü. Ultralytics bu ağırlıkların ve ondan eğitilen modellerin AGPL-3.0 kapsamında olduğunu belirtir ([lisans sayfası](https://www.ultralytics.com/license)). Eğitilmiş ağırlıklar depoda yer almaz.

## Sahne varlıkları

Yıkık şehir sahnelerindeki 3B modeller, [Gazebo Fuel](https://app.gazebosim.org/OpenRobotics/fuel/models) üzerinden **Open Robotics**'in modellerinden alındı. Yüzey dokuları [ambientCG](https://ambientcg.com)'den alındı. Varlık dosyaları depoya girmez, kurulumda indirilir ve SHA-256 özetleriyle doğrulanır (kayıt: [`yapilandirma/sahne_varliklari.json`](yapilandirma/sahne_varliklari.json)).

### Atıf gerektiren modeller (CC BY 4.0)

- "Scrubs" by Open Robotics, Gazebo Fuel, https://app.gazebosim.org/OpenRobotics/fuel/models/Scrubs/2, licensed under CC BY 4.0. Changes: scaled, rendered lying (rotated).
- "Rescue Randy" by Open Robotics (Ian Chen, Cole Biesemeyer), Gazebo Fuel, https://app.gazebosim.org/OpenRobotics/fuel/models/Rescue%20Randy/3, licensed under CC BY 4.0. Changes: scaled, rendered lying (rotated); thermal plugin removed.

### Gazebo Fuel modelleri (CC0 1.0)

Open Robotics. Atıf zorunlu değildir, kaynak olarak belirtilir.

| Model | Sürüm |
|---|---|
| [Casual female](https://app.gazebosim.org/OpenRobotics/fuel/models/Casual%20female/4) | 4 |
| [Standing person](https://app.gazebosim.org/OpenRobotics/fuel/models/Standing%20person/3) | 3 |
| [Collapsed House](https://app.gazebosim.org/OpenRobotics/fuel/models/Collapsed%20House/4) | 4 |
| [Collapsed police station](https://app.gazebosim.org/OpenRobotics/fuel/models/Collapsed%20police%20station/3) | 3 |
| [House 1](https://app.gazebosim.org/OpenRobotics/fuel/models/House%201/3) | 3 |
| [House 2](https://app.gazebosim.org/OpenRobotics/fuel/models/House%202/3) | 3 |
| [House 3](https://app.gazebosim.org/OpenRobotics/fuel/models/House%203/3) | 3 |
| [Post office](https://app.gazebosim.org/OpenRobotics/fuel/models/Post%20office/3) | 3 |
| [Fire Station](https://app.gazebosim.org/OpenRobotics/fuel/models/Fire%20Station/3) | 3 |
| [Police station](https://app.gazebosim.org/OpenRobotics/fuel/models/Police%20station/3) | 3 |
| [Hatchback](https://app.gazebosim.org/OpenRobotics/fuel/models/Hatchback/3) | 3 |
| [Hatchback red](https://app.gazebosim.org/OpenRobotics/fuel/models/Hatchback%20red/4) | 4 |
| [Hatchback blue](https://app.gazebosim.org/OpenRobotics/fuel/models/Hatchback%20blue/5) | 5 |
| [SUV](https://app.gazebosim.org/OpenRobotics/fuel/models/SUV/4) | 4 |
| [Pickup](https://app.gazebosim.org/OpenRobotics/fuel/models/Pickup/4) | 4 |
| [Jersey Barrier](https://app.gazebosim.org/OpenRobotics/fuel/models/Jersey%20Barrier/6) | 6 |

### ambientCG dokuları (CC0 1.0)

Atıf zorunlu değildir, kaynak olarak belirtilir. Lisans: [ambientCG](https://docs.ambientcg.com/license/).

| Doku | Çözünürlük |
|---|---|
| [Road007](https://ambientcg.com/view?id=Road007) | 1K-JPG |
| [Road012A](https://ambientcg.com/view?id=Road012A) | 1K-JPG |
| [Asphalt031](https://ambientcg.com/view?id=Asphalt031) | 1K-JPG |
| [Concrete034](https://ambientcg.com/view?id=Concrete034) | 1K-JPG |
| [Ground037](https://ambientcg.com/view?id=Ground037) | 1K-JPG |
| [Ground103](https://ambientcg.com/view?id=Ground103) | 1K-JPG |
| [Gravel040](https://ambientcg.com/view?id=Gravel040) | 1K-JPG |
| [Bricks105](https://ambientcg.com/view?id=Bricks105) | 1K-JPG |
| [Rocks011](https://ambientcg.com/view?id=Rocks011) | 1K-JPG |
| [Planks037A](https://ambientcg.com/view?id=Planks037A) | 1K-JPG |
