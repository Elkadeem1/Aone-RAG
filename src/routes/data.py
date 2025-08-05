from fastapi import FastAPI, APIRouter, Depends, UploadFile, status, Request, Query
from fastapi.responses import JSONResponse
from controllers import DataController, ProjectController
from helpers.config import get_settings, Settings
from enums import ResponseSignal
import aiofiles
import logging
import os
from bson import ObjectId
from helpers.file_reader import extract_text_from_file
from helpers.chunker import split_text_into_chunks
from controllers.DataController import DataController


logger = logging.getLogger("uvicorn.error")

data_router = APIRouter(
    prefix="/api/v1/data",
    tags=["api_v1", "data"],
)

@data_router.post("/upload/{project_id}")
async def upload_data(request: Request, project_id: str, file: UploadFile,
                      app_settings: Settings = Depends(get_settings)):
    data_controller= DataController()


    is_valid, result_signal = data_controller.validate_uploaded_file(file=file)

    if not is_valid:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": result_signal
            }
        )

    project_dir_path = ProjectController().get_project_path(project_id=project_id)
    file_path, file_id = data_controller.generate_unique_filepath(
        orig_file_name=file.filename,
        project_id=project_id
    )

    full_file_path = file_path


    try:
        async with aiofiles.open(file_path, "wb") as f:
            while chunk := await file.read(app_settings.FILE_DEFAULT_CHUNK_SIZE):
                await f.write(chunk)
    except Exception as e:

        logger.error(f"Error while uploading file: {e}")

        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "signal": ResponseSignal.FILE_UPLOAD_FAILED.value
            }
        )
    
    text = extract_text_from_file(full_file_path)
    chunks = split_text_into_chunks(text)

    await DataController.store_chunks_in_mongo(request.app.db, project_id, file_id, chunks)


    return JSONResponse(
            content={
                "signal": ResponseSignal.FILE_UPLOAD_SUCCESS.value,
                "file_id": file_id
            }
        )        


@data_router.post("/search/fulltext/{project_id}")
async def full_text_search(request: Request, project_id: str, query: str = Query(...)):
    results = await request.app.db["file_chunks"].find(
        {
            "project_id": project_id,
            "$text": {"$search": query}
        },
        {
            "score": {"$meta": "textScore"},
            "chunk_text": 1,
            "chunk_index": 1
        }
    ).sort([("score", {"$meta": "textScore"})]).to_list(length=10)

    # Convert ObjectId to string
    for r in results:
        r["_id"] = str(r["_id"])

    return {"results": results}
