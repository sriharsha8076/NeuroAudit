import { useState, type FormEvent } from 'react';
import { FolderArchive, GitBranch, Upload, X } from 'lucide-react';
import { api, ApiClientError } from '../api/client';
import type { ProjectResponse } from '../types/api';

interface ProjectUploadModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (project: ProjectResponse) => void;
}

export function ProjectUploadModal({ open, onClose, onCreated }: ProjectUploadModalProps) {
  const [sourceTab, setSourceTab] = useState<'ZIP' | 'GITHUB'>('ZIP');
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [repoUrl, setRepoUrl] = useState('');
  const [branch, setBranch] = useState('main');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) {
    return null;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      let created: ProjectResponse;
      if (sourceTab === 'ZIP') {
        if (!file) {
          setError('Please select a .zip repository archive');
          setSubmitting(false);
          return;
        }
        created = await api.uploadProjectZip(file, name, description);
      } else {
        created = await api.createProject({
          name: name.trim(),
          description: description.trim() || undefined,
          sourceType: 'GITHUB',
          repoUrl: repoUrl.trim(),
          branch: branch.trim() || undefined,
        });
      }
      setFile(null);
      setName('');
      setDescription('');
      setRepoUrl('');
      onCreated(created);
      onClose();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : 'Failed to create project');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 px-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <h2 className="text-lg font-semibold text-white">New Audited Project</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 flex rounded-lg border border-slate-800 bg-slate-950 p-1">
          <button
            type="button"
            onClick={() => {
              setSourceTab('ZIP');
              setError(null);
            }}
            className={`flex flex-1 items-center justify-center gap-2 rounded-md py-2 text-xs font-semibold transition ${
              sourceTab === 'ZIP'
                ? 'bg-cyan-500 text-slate-950'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <FolderArchive className="h-4 w-4" />
            Upload ZIP Archive
          </button>
          <button
            type="button"
            onClick={() => {
              setSourceTab('GITHUB');
              setError(null);
            }}
            className={`flex flex-1 items-center justify-center gap-2 rounded-md py-2 text-xs font-semibold transition ${
              sourceTab === 'GITHUB'
                ? 'bg-cyan-500 text-slate-950'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <GitBranch className="h-4 w-4" />
            GitHub URL
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {sourceTab === 'ZIP' ? (
            <div>
              <label htmlFor="zip-file-input" className="block text-xs font-medium text-slate-300">
                Repository ZIP File
              </label>
              <label
                htmlFor="zip-file-input"
                className="mt-1.5 flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-950/70 px-4 py-6 text-center transition hover:border-cyan-500/60"
              >
                <Upload className="h-6 w-6 text-cyan-400" />
                <span className="mt-2 text-sm font-medium text-slate-200">
                  {file ? file.name : 'Choose a .zip repository archive'}
                </span>
                <span className="mt-1 text-xs text-slate-500">
                  Secrets (.env, keys) and build folders are excluded automatically
                </span>
                <input
                  id="zip-file-input"
                  type="file"
                  accept=".zip,application/zip"
                  className="sr-only"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </label>
            </div>
          ) : (
            <>
              <div>
                <label htmlFor="repo-url-input" className="block text-xs font-medium text-slate-300">
                  Public GitHub Repository URL
                </label>
                <input
                  id="repo-url-input"
                  type="url"
                  required
                  value={repoUrl}
                  onChange={(e) => setRepoUrl(e.target.value)}
                  placeholder="https://github.com/sriharsha8076/NeuroAudit.git"
                  className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="branch-input" className="block text-xs font-medium text-slate-300">
                  Branch
                </label>
                <input
                  id="branch-input"
                  type="text"
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  placeholder="bug/unit-mismatch"
                  className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                />
              </div>
            </>
          )}

          <div>
            <label htmlFor="project-name-input" className="block text-xs font-medium text-slate-300">
              Project Name {sourceTab === 'ZIP' ? '(optional)' : ''}
            </label>
            <input
              id="project-name-input"
              type="text"
              required={sourceTab === 'GITHUB'}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="ChargeSphere Microservices"
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="project-desc-input" className="block text-xs font-medium text-slate-300">
              Description (optional)
            </label>
            <input
              id="project-desc-input"
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="EV charging & billing Kafka pipeline"
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300"
            >
              {error}
            </div>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              {submitting ? 'Uploading...' : sourceTab === 'ZIP' ? 'Upload Project' : 'Create Project'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
