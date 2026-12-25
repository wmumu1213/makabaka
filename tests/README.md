# Local smoke tests

From the repository directory containing `script-to-video-prompt/` and `tests/`:

```sh
python -B script-to-video-prompt/scripts/production.py schema
python -B script-to-video-prompt/scripts/checkpoints.py --help
python -B tests/test_v14_workflow.py -v
```

Python 3.10+ and Pillow are required for the PNG diagram checkpoint. Real-media commands additionally require local ffmpeg/ffprobe; neither test downloads assets nor contacts a provider. The fixture is a small original synthetic notebook scene. Its explicit test role declarations only exercise gates and byte pins, not an actual independent creative review, provider support or film quality. Additional independent tests of actual-media continuity and per-check failure modes are separate.
