from uuid import UUID

from fastapi import APIRouter, Body, HTTPException

from api.schemas.presets import PresetPatch, RenderOptions, VariationOptions
from api.schemas.responses import GeneratorInfo, GeneratorSchema, Health, SampleReference
from app.config import VERSION
from audio.generators.registry import GENERATORS
from models.asset import AudioAsset
from models.preset import GenerationRequest, GeneratorID, Preset, SoundSpecification
from models.render_job import RenderJob


def build_routes(workstation, jobs):
    router = APIRouter(prefix="/api/v1")

    @router.get("/health")
    def health() -> Health:
        return Health(version=VERSION)

    @router.get("/generators")
    def generators() -> list[GeneratorInfo]:
        return [GeneratorInfo(generator_id=key, name=generator.create().name)
                for key, generator in GENERATORS.items()]

    @router.get("/generators/{generator_id}/schema")
    def schema(generator_id: GeneratorID) -> GeneratorSchema:
        if generator_id not in GENERATORS:
            raise HTTPException(404, "Generator not found")
        return GeneratorSchema.model_validate(GENERATORS[generator_id].schema())

    @router.post("/generations", status_code=202)
    def generate(request: GenerationRequest) -> RenderJob:
        try:
            workstation.resolve(request)
            return jobs.submit(request)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except OverflowError as exc:
            raise HTTPException(429, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(503, f"Could not save job history: {exc}") from exc

    @router.get("/jobs")
    def list_jobs() -> list[RenderJob]:
        return jobs.list()

    @router.get("/jobs/{job_id}")
    def get_job(job_id: UUID) -> RenderJob:
        try:
            return jobs.get(job_id)
        except KeyError as exc:
            raise HTTPException(404, "Job not found") from exc

    @router.post("/jobs/{job_id}/cancel")
    def cancel_job(job_id: UUID) -> RenderJob:
        try:
            return jobs.cancel(job_id)
        except KeyError as exc:
            raise HTTPException(404, "Job not found") from exc

    @router.get("/presets")
    def presets() -> list[Preset]:
        return workstation.presets.list()

    @router.get("/presets/{preset_id}")
    def preset(preset_id: UUID) -> Preset:
        try:
            return workstation.presets.get(preset_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "Preset not found") from exc

    @router.patch("/presets/{preset_id}")
    def update_preset(preset_id: UUID, patch: PresetPatch) -> Preset:
        parent = preset(preset_id)
        try:
            sound = SoundSpecification.model_validate(
                parent.specification().model_dump() | patch.model_dump(exclude_unset=True))
            workstation.resolve(GenerationRequest(specification=sound))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return workstation.presets.save(sound, parent)

    def submit_preset(parent, options):
        try:
            return jobs.submit(GenerationRequest(specification=parent.specification(),
                                                **options.model_dump()), parent=parent)
        except OverflowError as exc:
            raise HTTPException(429, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(503, f"Could not save job history: {exc}") from exc

    @router.post("/presets/{preset_id}/render", status_code=202)
    def render_preset(preset_id: UUID, options: RenderOptions = RenderOptions()) -> RenderJob:
        return submit_preset(preset(preset_id), options)

    @router.post("/presets/{preset_id}/variations", status_code=202)
    def vary_preset(preset_id: UUID, options: VariationOptions = VariationOptions()) -> RenderJob:
        return submit_preset(preset(preset_id), options)

    @router.get("/assets")
    def assets() -> list[AudioAsset]:
        return workstation.assets.list()

    @router.get("/assets/{asset_id}")
    def asset(asset_id: UUID) -> AudioAsset:
        try:
            return workstation.assets.get(asset_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "Asset not found") from exc

    @router.post("/samples", status_code=201)
    def import_sample(data: bytes = Body(media_type="application/octet-stream")) -> SampleReference:
        try:
            return SampleReference(sample_id=workstation.samples.import_bytes(data))
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(422, str(exc)) from exc

    return router




