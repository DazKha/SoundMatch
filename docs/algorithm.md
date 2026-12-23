# Thuật toán nhận diện SoundMatch

1. **Giải mã.** FFmpeg đọc MP3, WAV, WebM/Opus và các định dạng được hỗ trợ. Tín hiệu được trộn thành mono, resample về 11.025 Hz, bỏ DC và chuẩn hóa biên độ.
2. **STFT.** Dùng cửa sổ Hann dài 2.048 mẫu và hop 256 mẫu, tương đương 23,2 ms. Spectrogram cho biết năng lượng theo thời gian và tần số.
3. **Spectral peaks.** Tìm cực đại cục bộ trong dải 180–5.000 Hz trên phổ log. Trong nhóm ba frame, giữ tối đa sáu đỉnh mạnh nhất rồi sắp lại theo thời gian. Cách này giúp các đỉnh mạnh ở cuối nhóm có cơ hội được chọn.
4. **Fingerprint.** Với mỗi anchor, chia vùng target thành các nhóm tám frame theo khoảng cách tới anchor. Chọn đỉnh mạnh nhất trong từng nhóm, lấy tối đa năm nhóm đầu có đỉnh và chỉ dùng target cách anchor khoảng 0,1–2 giây. Hai chỉ số frequency bin và chênh lệch frame đã lượng tử hóa tạo thành một khóa số nguyên. SQLite lưu khóa cùng track ID và thời điểm anchor. SHA-256 chỉ dùng để kiểm tra file trùng khi nhập thư viện.
5. **Time-offset voting.** Với mỗi khóa trùng, lấy thời điểm anchor trong bài trừ thời điểm anchor trong query. Cửa sổ trượt rộng tối đa 40 ms gom các offset nhất quán. Một fingerprint instance của query góp tối đa một đơn vị support trong mỗi cửa sổ. Xếp hạng bằng distinct support và dùng raw votes để phân xử khi bằng điểm.
6. **Quyết định và timestamp.** Coverage là distinct support chia số fingerprint của query. Margin là chênh lệch distinct support giữa hai bài đứng đầu chia support của bài đứng đầu. Ứng dụng kiểm tra raw votes, coverage và margin. Median offset trong cửa sổ thắng ước lượng vị trí bắt đầu. Chorus lặp có thể tạo nhiều vị trí hợp lý.

## Nguyên nhân lỗi

Matcher cũ ghép tiếp các bucket cách nhau tối đa ba bin 120 ms. Chuỗi các bucket gần nhau tạo được một cụm rất dài. Với `mic-failure.webm`, cụm thắng của bài sai trải dài 59,6 giây, với 1.259 votes rải trong 444 bucket. Bucket đông nhất chỉ có 12 votes. Cửa sổ 40 ms giới hạn trực tiếp độ rộng, cho “Thinking Out Loud” 74 support ở 8,916 giây với fingerprint cũ. Runner-up có 9 support. Cùng file đó có ít năng lượng 180–500 Hz hơn bản gốc ở đoạn tương ứng. Hai thay đổi về chọn đỉnh và target giúp tăng số fingerprint ổn định qua đường thu.

## Cách đo

- Thư viện có 33 bài từ playlist người dùng, giấy phép chưa được xác minh. File ngoài thư viện chỉ dùng làm query.
- Seed 529232 tạo bốn đoạn 12 giây để hiệu chỉnh cho mỗi bài đã index và mỗi bài trong 16 bài unknown dành cho hiệu chỉnh. Tập test gồm một đoạn khác cho mỗi bài đã index và 16 bài unknown khác. Chọn ngưỡng bằng dữ liệu hiệu chỉnh và các bản thu microphone phát triển. Báo cáo riêng top-1 trước ngưỡng, đúng/sai sau ngưỡng và từ chối.
- `benchmark_demo.py` dùng các đoạn 3, 5, 8 và 12 giây ở đầu, giữa và vị trí theo seed. Mỗi bài có thêm một đoạn để thử lần lượt MP3 32/64/128 kbps, nhiễu Gaussian 0/10/20 dB, band-pass, giảm tần số thấp, phản xạ phòng đơn giản, đổi gain và nhiễu nền. Báo cáo synthetic riêng khỏi các bản thu vật lý.
- `evaluate_v1_1.py` kiểm tra 23 bài đã index và 10 bài giữ lại từ playlist. Evaluation Lab hiển thị phép đo này. Ngưỡng của phép đo nằm trong `thresholds-playlist-split.json`.

Xem lệnh chạy và thứ tự demo trong [DEMO.md](DEMO.md).

## Kết quả trước và sau

| Chỉ số | Baseline | Release |
| --- | ---: | ---: |
| Top-1, clean 12 s | 32/33 | 33/33 |
| Chấp nhận đúng, clean 12 s | 19/33 | 33/33 |
| Chấp nhận sai, clean 12 s | 0/33 | 0/33 |
| Từ chối đúng unknown 12 s | 16/16 | 16/16 |
| Top-1 và chấp nhận đúng, năm mic phát triển | 0/5 và 0/5 | 1/5 và 1/5 |
| Top-1 và chấp nhận đúng, năm mic kiểm tra mới | 5/5 và 3/5 | 5/5 và 5/5 |
| Sai số timestamp của top-1 đúng, median / p95 | 6,5 / 1.789,1 ms | 6,0 / 11,4 ms |
| Thời gian xử lý 49 query, trung bình / p95 | 416 / 769 ms | 355 / 552 ms |
| Kích thước SQLite | 237.830.144 byte | 224.145.408 byte |

Thời gian xử lý trong bảng gồm tạo fingerprint và tra SQLite trên tín hiệu đã giải mã. So sánh timestamp dùng vị trí bắt đầu của clip clean và offset thắng. Ngưỡng chính thức là **16 raw votes, 1% distinct coverage và 10% margin**. Trên tập hiệu chỉnh, hệ thống chấp nhận đúng 131/132 clip clean và từ chối 64/64 clip unknown, với 0 nhận sai.

### Các thử nghiệm

| Cấu hình | Top-1 clean trên 22 đoạn pilot | Support ở 8,916 s của file mic lỗi | Top-1 đúng trên năm mic phát triển |
| --- | ---: | ---: | ---: |
| Cửa sổ 40 ms, fingerprint cũ | 22/22 | 74 | 2/5 |
| Cửa sổ 80 ms, fingerprint cũ | 22/22 | 76 | 2/5 |
| Cửa sổ 120 ms, fingerprint cũ | 22/22 | 77 | 2/5 |
| Cửa sổ 200 ms, fingerprint cũ | 22/22 | 78 | 1/5 |
| Cực đại local trong histogram, vùng lân cận ±1 hop | 22/22 | 81 | 1/5 |
| Chỉ bin mạnh nhất, vùng lân cận ±1 hop | 22/22 | 81 | 1/5 |
| Cửa sổ 40 ms, chọn peak mạnh | 22/22 | 160 | 1/5 |
| Cửa sổ 40 ms, chọn peak và năm target mạnh | 22/22 | 263 | 1/5 |
| Tám target mạnh | 22/22 | 456 | 1/5 |
| Mười target mạnh | 22/22 | 549 | 1/5 |
| Spectral whitening nhẹ và năm target mạnh | 22/22 | 331 | 1/5 |

Các top-1 yếu từ cửa sổ khác nhau có thể rơi vào đoạn lặp hoặc do trùng khóa. Ví dụ ở 40 ms với fingerprint cũ, một clip “Thinking Out Loud” khác đứng đầu với bảy support nhưng offset 155,852 s, trong khi đoạn phát ở đầu bài. 40 ms có margin lớn nhất cho clip lỗi trong các cách chia cửa sổ đã đo và đứng đầu đúng ở hai bản thu cũ trước ngưỡng. Tăng lên tám hoặc mười target làm index lớn hơn khoảng 60% hoặc 100% so với năm target mà số clip mic nhận diện đúng giữ nguyên. Whitening tăng support cho clip lỗi nhưng chưa cải thiện số clip được nhận. Bản release dùng năm target và phổ log gốc. Ở pilot band-pass chín bài, median support tăng từ 832 lên 1.148 khi chọn target mạnh; cả hai cấu hình nhận đúng 9/9.

Mật độ fingerprint median của clean và unknown 12 giây lần lượt là 382 và 386 mỗi giây. Năm bản thu phát triển có khoảng 325–403 fingerprint mỗi giây. Mật độ tương đương nhưng match rải rác ở các bản thu yếu, nên giảm số fingerprint đồng loạt chưa có căn cứ. Prototype nới ±1 FFT bin từ lần trước làm margin của clip lỗi còn 1,3% và chỉ chấp nhận đúng 0/23 clip clean ở ngưỡng cũ.

### Microphone vật lý

File lỗi của người dùng, `mic-failure.webm`, được nhận đúng là **Thinking Out Loud**, offset **8,916 s**, **263** distinct support trên **4.231** fingerprint, coverage **6,22%**, margin **93,16%**. Trước khi sửa, “Something Just Like This” đứng đầu và query bị từ chối. Bốn clip cũ còn lại đều bị từ chối với top-1 sai. Tất cả năm clip phát triển có 0 chấp nhận sai.

Năm bản thu kiểm tra mới gồm “Thinking Out Loud”, “Something Just Like This”, “Firework”, “7 Years” và “Shape of You”. Phát qua loa tích hợp và thu bằng MacBook Pro Microphone. Chrome báo đầu vào mono 96 kHz, echo cancellation, noise suppression và auto gain control đều tắt. File tải xuống là WebM/Opus mono 48 kHz, dài 11,939 s, mức peak từ −10,54 đến −5,32 dBFS. FFmpeg giải mã cả năm file. Tất cả được chấp nhận đúng. Thời gian từ file đến kết quả, gồm giải mã, trung bình 325 ms và p95 412 ms. Lần thử thêm với “Firework” ở một vị trí khác được API nhận đúng trực tiếp từ màn hình ghi âm và xuất file để phát lại.

Các phép đo mới chỉ xác nhận đường thu của máy đã thử. Chất lượng ở phòng học, thiết bị khác và với unknown qua microphone vẫn chưa được đo.

### Độ bền và thời gian xử lý

| Độ dài clip clean | Top-1 trước → sau | Chấp nhận đúng trước → sau |
| --- | ---: | ---: |
| 3 giây | 89 → 94 / 99 | 68 → 91 / 99 |
| 5 giây | 94 → 97 / 99 | 70 → 97 / 99 |
| 8 giây | 95 → 98 / 99 | 67 → 97 / 99 |
| 12 giây | 95 → 99 / 99 | 56 → 99 / 99 |

Không có chấp nhận sai trong 396 query clean ở mỗi cấu hình. Release nhận đúng 33/33 query cho từng mức MP3 32, 64 và 128 kbps, từng mức nhiễu Gaussian 0, 10 và 20 dB SNR, và từng biến đổi microphone mô phỏng. Baseline chỉ chấp nhận 1/33 ở 0 dB và 8/33 với phản xạ đơn giản. Silence bị từ chối. Backend tests cũng kiểm tra speech và nhiễu môi trường tổng hợp.

Trên 759 query clean và mô phỏng, trung bình là 274 ms và p95 là 493 ms, tính từ tín hiệu đã giải mã. Kết quả từng query nằm trong `backend/data/evaluation/demo/robustness.csv`. Với index thử nghiệm 23 bài, Evaluation Lab chấp nhận đúng 23/23 bài và từ chối 10/10 bài giữ lại. File CSV tải được khi chặn mạng bên ngoài và ngưỡng production giữ nguyên.
