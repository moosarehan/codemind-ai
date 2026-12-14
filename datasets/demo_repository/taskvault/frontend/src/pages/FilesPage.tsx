import { ChangeEvent, useEffect, useState } from "react";
import { deleteFile, FileItem, listFiles, uploadFile } from "../api/client";
import { FileList } from "../components/FileList";

export function FilesPage({ onLogout }: { onLogout: () => void }) {
  const [files, setFiles] = useState<FileItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    try {
      setFiles(await listFiles());
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    await uploadFile(file);
    await refresh();
  }

  async function handleDelete(id: number) {
    await deleteFile(id);
    await refresh();
  }

  return (
    <main>
      <header>
        <h2>My files</h2>
        <button onClick={onLogout}>Log out</button>
      </header>
      <input type="file" onChange={handleUpload} />
      {error && <p role="alert">{error}</p>}
      <FileList files={files} onDelete={handleDelete} />
    </main>
  );
}
