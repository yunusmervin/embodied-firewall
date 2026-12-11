from io import BytesIO

from robot.go2_camera import jpeg_frames, write_frame


def test_multipart_frames_are_extracted_and_replace_previous_frame(tmp_path):
    first = b"\xff\xd8one\xff\xd9"
    second = b"\xff\xd8two\xff\xd9"
    wire = BytesIO(b"\r\n--frame\r\n" + first + b"\r\n--frame\r\n" + second)
    frames = list(jpeg_frames(wire))
    assert frames == [first, second]
    path = tmp_path / "camera.jpg"
    for frame in frames:
        write_frame(path, frame)
    assert path.read_bytes() == second
    assert list(tmp_path.iterdir()) == [path]
