# Accuracy filter test — 2026-12-29

the maintainer: "Now let's run a test to see if that helped accuracy" after deleting fee framing.
Script: accuracy_filter_test.py (paper log Coinbase-graded, ties excluded; ChartScanAI 200-day sim).

```
paper log graded rows: 1048

=== PAPER LOG: all vs passed old edge>=+3c filter vs suppressed ===
(filter = voice's own logged old edge where it has one, else the
 row's core logged edge; old edge = model% - ask - est. fee)

core call
  (a) all directional : 248/491=50.5%  UP 100/201=49.8%  DOWN 148/290=51.0% Brier=0.2559(n=440)
  (b) passed edge>=+3c: 51/180=28.3%  UP 17/74=23.0%  DOWN 34/106=32.1% Brier=0.2937(n=180)
  (c) suppressed      : 197/311=63.3%  UP 83/127=65.4%  DOWN 114/184=62.0% Brier=0.2298(n=260)

AI-enhanced selective
  (a) all directional : 249/445=56.0%  UP 122/204=59.8%  DOWN 127/241=52.7% Brier=0.2090(n=445)
  (b) passed edge>=+3c: 25/36=69.4%  UP 14/17=82.4%  DOWN 11/19=57.9% Brier=0.2399(n=36)
  (c) suppressed      : 224/409=54.8%  UP 108/187=57.8%  DOWN 116/222=52.3% Brier=0.2063(n=409)

AllAboutAI selective
  (a) all directional : 227/418=54.3%  UP 88/151=58.3%  DOWN 139/267=52.1% Brier=0.2090(n=418)
  (b) passed edge>=+3c: 98/164=59.8%  UP 45/68=66.2%  DOWN 53/96=55.2% Brier=0.2043(n=164)
  (c) suppressed      : 129/254=50.8%  UP 43/83=51.8%  DOWN 86/171=50.3% Brier=0.2120(n=254)

trade model selective
  (a) all directional : 53/84=63.1%  UP 22/37=59.5%  DOWN 31/47=66.0% Brier=0.2348(n=84)
  (b) passed edge>=+3c: 16/31=51.6%  UP 8/13=61.5%  DOWN 8/18=44.4% Brier=0.2484(n=31)
  (c) suppressed      : 37/53=69.8%  UP 14/24=58.3%  DOWN 23/29=79.3% Brier=0.2269(n=53)

LightGBM selective
  (a) all directional : 63/100=63.0%  UP 28/46=60.9%  DOWN 35/54=64.8% Brier=0.2375(n=100)
  (b) passed edge>=+3c: 37/47=78.7%  UP 20/26=76.9%  DOWN 17/21=81.0% Brier=0.2192(n=47)
  (c) suppressed      : 26/53=49.1%  UP 8/20=40.0%  DOWN 18/33=54.5% Brier=0.2537(n=53)

ridge+LightGBM blend selective
  (a) all directional : 60/95=63.2%  UP 24/41=58.5%  DOWN 36/54=66.7% Brier=0.2362(n=95)
  (b) passed edge>=+3c: 34/45=75.6%  UP 17/23=73.9%  DOWN 17/22=77.3% Brier=0.2215(n=45)
  (c) suppressed      : 26/50=52.0%  UP 7/18=38.9%  DOWN 19/32=59.4% Brier=0.2495(n=50)

CryptoBERT direction
  (a) all directional : 472/945=49.9%  UP 429/866=49.5%  DOWN 43/79=54.4% Brier=0.2704(n=945)
  (b) passed edge>=+3c: 190/374=50.8%  UP 177/346=51.2%  DOWN 13/28=46.4% Brier=0.2707(n=374)
  (c) suppressed      : 282/571=49.4%  UP 252/520=48.5%  DOWN 30/51=58.8% Brier=0.2702(n=571)

fade |v|>=0.3
  (a) all directional : 82/214=38.3%  UP 50/115=43.5%  DOWN 32/99=32.3%
  (b) passed edge>=+3c: 32/63=50.8%  UP 18/34=52.9%  DOWN 14/29=48.3%
  (c) suppressed      : 50/151=33.1%  UP 32/81=39.5%  DOWN 18/70=25.7%

ChartScanAI paper >=55
  (a) all directional : 5/13=38.5%  UP 5/11=45.5%  DOWN 0/2=0.0%
  (b) passed edge>=+3c: 1/5=20.0%  UP 1/4=25.0%  DOWN 0/1=0.0%
  (c) suppressed      : 4/8=50.0%  UP 4/7=57.1%  DOWN 0/1=0.0%

ChartScanAI paper >=65
  (a) all directional : 1/5=20.0%  UP 1/5=20.0%  DOWN n=0
  (b) passed edge>=+3c: 0/3=0.0%  UP 0/3=0.0%  DOWN n=0
  (c) suppressed      : 1/2=50.0%  UP 1/2=50.0%  DOWN n=0

=== CHARTSCANAI 200-DAY SIM (alerts |score|>=55, enter min 3) ===
(old edge reconstructed from sim fair value: directional
 p_fair3% - ask - est. fee >= +3c, the old ENTER condition form)

ChartScanAI sim >=55
  (a) all alerts      : 2805/5198=54.0%  UP 1468/2650=55.4%  DOWN 1337/2548=52.5%
  (b) passed edge>=+3c: 452/1645=27.5%  UP 263/838=31.4%  DOWN 189/807=23.4%
  (c) suppressed      : 2353/3553=66.2%  UP 1205/1812=66.5%  DOWN 1148/1741=65.9%

ChartScanAI sim >=65
  (a) all alerts      : 1066/1922=55.5%  UP 575/996=57.7%  DOWN 491/926=53.0%
  (b) passed edge>=+3c: 185/617=30.0%  UP 116/331=35.0%  DOWN 69/286=24.1%
  (c) suppressed      : 881/1305=67.5%  UP 459/665=69.0%  DOWN 422/640=65.9%
```
