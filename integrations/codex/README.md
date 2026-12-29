# Local client workflow

1. Read `GET http://127.0.0.1:8765/api/v1/generators` and pick a generator.
2. Fetch `/api/v1/generators/{generator_id}/schema`. For recipe-level control use its `parameters` schema. For explicit layers and effects use `specification` and start from the returned `defaults`.
3. Upload required WAV, AIFF or FLAC files to `POST /api/v1/samples` as `application/octet-stream` and use the returned sample IDs.
4. Submit `POST /api/v1/generations`. Set the seed, variant count, variation amount and export settings. For Godot, set `export_settings.godot` and select one or two channels.
5. Poll `GET /api/v1/jobs/{job_id}`. Resolve preset IDs and asset IDs through their endpoints. Asset paths refer to the local machine. If a job fails or is cancelled, inspect its completed result IDs.
6. Refresh the desktop preset library to edit a result. The API can create an immutable revision with `PATCH /api/v1/presets/{preset_id}`.

Recipe example:

```json
{
  "generator": "sword-swing",
  "parameters": {"texture": 0.85, "duration": 0.4},
  "count": 3,
  "variation": 0.5,
  "seed": 7182,
  "export_settings": {"sample_rate": 48000, "channels": 1, "godot": true}
}
```

ElevenLabs uses the same jobs and assets. Configure the key on the host in the desktop Settings
or through `ELEVENLABS_API_KEY`; never send it in generation JSON. Fetch the `elevenlabs`
generator schema for full prompt, model, loop, influence and duration control. A short request is:

```json
{"generator": "elevenlabs", "description": "An ancient stone door closes, no music", "count": 1,
 "seed": 42, "export_settings": {"sample_rate": 48000, "bit_depth": 16, "channels": 1}}
```

For a full specification, use `generator_type: "elevenlabs"`, `layers: []`,
`duration: 2` and `elevenlabs: {"prompt": "...", "model_id": "eleven_text_to_sound_v3"}`.
Each new seed selects a paid take, not a reproducible provider seed. Re-rendering an unchanged
take reuses its cached source. A failed/uncertain submission is never automatically retried.
