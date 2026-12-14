import { FileItem } from "../api/client";

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function FileList({ files, onDelete }: { files: FileItem[]; onDelete: (id: number) => void }) {
  if (files.length === 0) return <p>No files uploaded yet.</p>;
  return (
    <ul className="file-list">
      {files.map((f) => (
        <li key={f.id}>
          <span>{f.filename}</span> <small>{formatSize(f.size_bytes)}</small>
          <button onClick={() => onDelete(f.id)} aria-label={`Delete ${f.filename}`}>Delete</button>
        </li>
      ))}
    </ul>
  );
}
