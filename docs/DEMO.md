# Demo SoundMatch

## Chạy trước buổi demo

Tại thư mục SoundMatch, mở hai terminal:

```bash
.venv/bin/python -m uvicorn app.api:app --app-dir backend
```

```bash
npm --prefix frontend run dev
```

Mở <http://127.0.0.1:5173>. Kiểm tra trạng thái **Local engine**, 33 bài trong **Music library**, file mẫu trong `backend/data/demo/` và bảng **Evaluation lab**. Nếu máy cần cài thư viện hoặc rebuild index, làm trước buổi demo theo [README.md](../README.md).

Kết quả trên MacBook đã thử là 5/5 clip vật lý mới và thêm một lần thu trực tiếp trong giao diện. Nếu dùng loa hoặc microphone khác trong phòng học, thử trước bằng “Firework” hoặc “Shape of You”. Dùng các clip dự phòng nếu âm thanh môi trường làm giảm độ rõ.

## Trình tự

1. Mở **Recognize**, tải một clip 12 giây từ thư mục demo. Đọc tên bài và vị trí ước lượng. Có thể dùng **Try sample** để minh họa trực tiếp với đoạn lấy từ thư viện.
2. Tải clip unknown để minh họa cơ chế từ chối. Kiểm tra tên bài và nghệ sĩ trong đường dẫn **Find on YouTube** khi có mạng.
3. Mở **Music library**, thử preview một bài. Trong **Signal inspector**, chọn một đoạn và giải thích waveform, spectrogram, constellation map và cửa sổ time-offset có nhiều distinct support nhất.
4. Mở **Evaluation lab**, giải thích top-1 và số clip chấp nhận đúng, rồi xuất CSV. Lab dùng index thử nghiệm với 10 bài giữ lại làm unknown.
5. Nếu muốn thử microphone, dùng loa và microphone đã kiểm tra và phát khoảng 12 giây ở đoạn nhạc rõ. Dùng **Download recording** để lưu đúng file WebM gửi đến API. Nếu capture bị yếu hoặc trả unknown, chuyển ngay sang file demo.

## Clip dự phòng

Các đoạn WAV dài 12 giây chạy qua cùng engine nhận diện. Bốn bài trong bảng đều được nhận đúng ở đầu, giữa và đoạn chọn theo seed trong benchmark 12 giây. Các file và `manifest.json` nằm dưới `backend/data/demo/`.

| File | Bài nguồn | Vị trí cắt | Kết quả mong đợi |
| --- | --- | ---: | --- |
| `01-7-years.wav` | 7 Years | 16,370 s | 7 Years |
| `02-firework.wav` | Firework | 47,500 s | Firework |
| `03-shape-of-you.wav` | Shape of You | 53,200 s | Shape of You |
| `04-thinking-out-loud.wav` | Thinking Out Loud | 8,916 s | Thinking Out Loud |
| `05-bad-habits.wav` | Bad Habits, Ed Sheeran | 32,000 s | Unknown |

## Câu hỏi giảng viên có thể hỏi

**Vì sao dùng hai đỉnh?** Một đỉnh có thể xuất hiện trong rất nhiều bài. Hai tần số cùng khoảng cách thời gian giúp fingerprint dễ phân biệt hơn.

**Vì sao nhóm theo offset?** Nếu query bắt đầu tại giây thứ 40, nhiều cặp trùng từ bài đúng có offset gần 40 giây. Giới hạn cửa sổ 40 ms ngăn các điểm rời rạc gom thành một cụm dài.

**Top-1 và nhận diện đúng khác nhau thế nào?** Top-1 chỉ là bài có điểm cao nhất. Ứng dụng chỉ trả tên bài khi điểm hỗ trợ, coverage và margin đều qua ngưỡng.

**Vì sao timestamp đôi khi lệch?** Một chorus có thể lặp lại. Mỗi đoạn lặp tạo một offset đủ mạnh, nên giao diện có thể hiển thị nhiều vị trí.

**Có chạy offline được không?** Có. FFmpeg, SQLite, backend và frontend chạy trên máy. YouTube là liên kết tìm kiếm bên ngoài.

**Giới hạn thực tế là gì?** Độ tin cậy phụ thuộc cách thu âm, âm lượng và tiếng nền. Thư viện chỉ có 33 bài và giấy phép của playlist chưa được xác minh. Giữ các file nguồn và file demo trên máy.
