import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('NeuroAudit Dashboard', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('walks through login, ZIP upload, polling, evidence highlighting, diagnosis, and VERIFIED sandbox execution', async () => {
    let uploaded = false;
    let analyzed = false;
    let testGenerated = false;
    let testExecuted = false;

    const projectId = '11111111-1111-1111-1111-111111111111';
    const findingId = '22222222-2222-2222-2222-222222222222';
    const testId = '33333333-3333-3333-3333-333333333333';

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      const method = (init?.method || 'GET').toUpperCase();

      if (url.endsWith('/auth/login') && method === 'POST') {
        return jsonResponse({
          accessToken: 'jwt-test-token',
          tokenType: 'Bearer',
          expiresInMs: 86400000,
          user: {
            id: 'u1',
            username: 'alice',
            email: 'alice@neuroaudit.dev',
            role: 'USER',
            createdAt: '2026-12-11T12:00:00Z',
          },
        });
      }

      if (url.endsWith('/auth/me')) {
        return jsonResponse({
          id: 'u1',
          username: 'alice',
          email: 'alice@neuroaudit.dev',
          role: 'USER',
          createdAt: '2026-12-11T12:00:00Z',
        });
      }

      if (url.endsWith('/projects') && method === 'GET') {
        return jsonResponse(
          uploaded || analyzed
            ? [
                {
                  id: projectId,
                  name: 'ChargeSphere Bug',
                  description: 'Wh vs kWh mismatch',
                  sourceType: 'ZIP',
                  repoUrl: null,
                  branch: null,
                  archiveFilename: 'chargesphere-bug.zip',
                  status: analyzed ? 'COMPLETED' : 'CREATED',
                  createdAt: '2026-12-11T12:00:00Z',
                  updatedAt: '2026-12-11T12:00:00Z',
                },
              ]
            : []
        );
      }

      if (url.endsWith('/projects/upload') && method === 'POST') {
        uploaded = true;
        return jsonResponse(
          {
            id: projectId,
            name: 'ChargeSphere Bug',
            description: 'Wh vs kWh mismatch',
            sourceType: 'ZIP',
            repoUrl: null,
            branch: null,
            archiveFilename: 'chargesphere-bug.zip',
            status: 'CREATED',
            createdAt: '2026-12-11T12:00:00Z',
            updatedAt: '2026-12-11T12:00:00Z',
          },
          201
        );
      }

      if (url.endsWith(`/projects/${projectId}/analyze`) && method === 'POST') {
        analyzed = true;
        return jsonResponse(
          {
            jobId: 'job-1',
            projectId,
            projectStatus: 'PENDING',
            jobStatus: 'PENDING',
            currentStage: 'QUEUED',
            totalServices: 0,
            totalFindings: 0,
            warnings: [],
            errorMessage: null,
            startedAt: null,
            completedAt: null,
            createdAt: '2026-12-11T12:00:00Z',
          },
          202
        );
      }

      if (url.endsWith(`/projects/${projectId}/status`)) {
        return jsonResponse({
          jobId: analyzed ? 'job-1' : null,
          projectId,
          projectStatus: analyzed ? 'COMPLETED' : 'CREATED',
          jobStatus: analyzed ? 'COMPLETED' : 'NONE',
          currentStage: analyzed ? 'COMPLETED' : 'NOT_STARTED',
          totalServices: analyzed ? 2 : 0,
          totalFindings: analyzed ? 1 : 0,
          warnings: [],
          errorMessage: null,
          startedAt: null,
          completedAt: null,
          createdAt: '2026-12-11T12:00:00Z',
        });
      }

      if (url.endsWith(`/projects/${projectId}/services`)) {
        return jsonResponse({
          projectId,
          services: analyzed
            ? [
                {
                  id: 's1',
                  name: 'charging-service',
                  rootPath: 'charging-service',
                  artifactId: 'charging-service',
                  port: 8081,
                  metadataJson: '{}',
                },
                {
                  id: 's2',
                  name: 'billing-service',
                  rootPath: 'billing-service',
                  artifactId: 'billing-service',
                  port: 8082,
                  metadataJson: '{}',
                },
              ]
            : [],
          dependencies: analyzed
            ? [
                {
                  id: 'd1',
                  sourceService: 'charging-service',
                  targetService: 'billing-service',
                  dependencyType: 'KAFKA',
                  channelName: 'energy.consumed',
                  eventName: 'EnergyConsumedEvent',
                  evidenceFile: null,
                  evidenceLineStart: null,
                  evidenceLineEnd: null,
                },
              ]
            : [],
        });
      }

      if (url.endsWith(`/projects/${projectId}/findings`)) {
        return jsonResponse(
          analyzed
            ? [
                {
                  id: findingId,
                  projectId,
                  analysisJobId: 'job-1',
                  externalFindingId: 'f1',
                  status: testExecuted ? 'VERIFIED' : 'CANDIDATE',
                  category: 'UNIT_MISMATCH',
                  severity: 'CRITICAL',
                  services: ['charging-service', 'billing-service'],
                  eventName: 'EnergyConsumedEvent',
                  topic: 'energy.consumed',
                  fieldName: 'energy',
                  producerUnit: 'Wh',
                  consumerUnit: 'kWh',
                  scaleFactor: 1000,
                  title: 'Semantic unit mismatch on EnergyConsumedEvent.energy (Wh vs kWh)',
                  summary: 'charging-service emits Wh while billing-service bills kWh.',
                  hasDiagnosis: true,
                  createdAt: '2026-12-11T12:00:02Z',
                  updatedAt: '2026-12-11T12:00:02Z',
                },
              ]
            : []
        );
      }

      if (url.endsWith(`/projects/${projectId}/report`)) {
        return jsonResponse({
          reportId: 'r1',
          projectId,
          projectName: 'ChargeSphere Bug',
          projectStatus: 'COMPLETED',
          analysisJobId: 'job-1',
          summary: {
            totalServices: 2,
            totalDependencies: 1,
            totalFindings: 1,
            verifiedFindings: testExecuted ? 1 : 0,
            suspectedFindings: 0,
            candidateFindings: testExecuted ? 0 : 1,
            findingsBySeverity: { CRITICAL: 1 },
            findingsByCategory: { UNIT_MISMATCH: 1 },
            services: ['charging-service', 'billing-service'],
            warnings: [],
          },
          healthScore: testExecuted ? 60 : 70,
          riskLevel: 'CRITICAL',
          verificationRate: testExecuted ? 1.0 : 0.0,
          serviceBreakdown: [
            {
              name: 'charging-service',
              port: 8081,
              inboundDependencies: 0,
              outboundDependencies: 1,
              totalFindings: 1,
              criticalFindings: 1,
              verifiedFindings: testExecuted ? 1 : 0,
              riskLevel: 'CRITICAL',
            },
            {
              name: 'billing-service',
              port: 8082,
              inboundDependencies: 1,
              outboundDependencies: 0,
              totalFindings: 1,
              criticalFindings: 1,
              verifiedFindings: testExecuted ? 1 : 0,
              riskLevel: 'CRITICAL',
            },
          ],
          ragTraces: [
            {
              findingId,
              externalFindingId: 'f1',
              title: 'Semantic unit mismatch on EnergyConsumedEvent.energy (Wh vs kWh)',
              category: 'UNIT_MISMATCH',
              severity: 'CRITICAL',
              status: testExecuted ? 'VERIFIED' : 'CANDIDATE',
              hasDiagnosis: true,
              rewrittenQueries: ['charging-service Wh unit', 'billing-service kWh calculation'],
              retrievedChunkIds: ['chunk-prod-1', 'chunk-cons-2'],
              validatedCitationsCount: 5,
              rejectedClaims: [],
              injectionAttemptsDetected: 0,
              confidence: 0.96,
              targetFiles: ['BillingService.java'],
            },
          ],
          recommendations: [
            '[VERIFIED / CRITICAL] Normalize Wh to kWh in BillingService (review BillingService.java) — requires human approval.',
          ],
          createdAt: '2026-12-11T12:00:03Z',
        });
      }

      if (url.endsWith(`/projects/${projectId}/rag-trace`)) {
        return jsonResponse({
          projectId,
          projectName: 'ChargeSphere Bug',
          jobStatus: 'COMPLETED',
          currentStage: 'COMPLETED',
          totalTraces: 1,
          totalValidatedCitations: 5,
          totalInjectionsBlocked: 0,
          traces: [
            {
              findingId,
              externalFindingId: 'f1',
              title: 'Semantic unit mismatch on EnergyConsumedEvent.energy (Wh vs kWh)',
              category: 'UNIT_MISMATCH',
              severity: 'CRITICAL',
              status: testExecuted ? 'VERIFIED' : 'CANDIDATE',
              hasDiagnosis: true,
              rewrittenQueries: ['charging-service Wh unit', 'billing-service kWh calculation'],
              retrievedChunkIds: ['chunk-prod-1', 'chunk-cons-2'],
              validatedCitationsCount: 5,
              rejectedClaims: [],
              injectionAttemptsDetected: 0,
              confidence: 0.96,
              targetFiles: ['BillingService.java'],
            },
          ],
        });
      }

      if (url.endsWith(`/findings/${findingId}`)) {
        return jsonResponse({
          id: findingId,
          projectId,
          analysisJobId: 'job-1',
          externalFindingId: 'f1',
          status: testExecuted ? 'VERIFIED' : 'CANDIDATE',
          category: 'UNIT_MISMATCH',
          severity: 'CRITICAL',
          services: ['charging-service', 'billing-service'],
          eventName: 'EnergyConsumedEvent',
          topic: 'energy.consumed',
          fieldName: 'energy',
          producerUnit: 'Wh',
          consumerUnit: 'kWh',
          scaleFactor: 1000,
          title: 'Semantic unit mismatch on EnergyConsumedEvent.energy (Wh vs kWh)',
          summary: 'charging-service emits Wh while billing-service bills kWh.',
          diagnosis: {
            finding_id: 'f1',
            status: testExecuted ? 'VERIFIED' : 'CANDIDATE',
            rewritten_queries: ['Wh vs kWh'],
            validated_citations_count: 2,
            rejected_claims: [],
            injection_attempts_detected: 0,
            retrieved_chunk_ids: ['c1'],
            diagnosis: {
              what: {
                claim: 'Producer emits energy in Wh while consumer treats it as kWh.',
                citations: [
                  {
                    file_path: 'charging-service/src/main/java/ChargingEventProducer.java',
                    line_start: 2,
                    line_end: 3,
                  },
                ],
              },
              origin: {
                claim: 'ChargingEventProducer sets unit="Wh" with 25000.',
                citations: [
                  {
                    file_path: 'charging-service/src/main/java/ChargingEventProducer.java',
                    line_start: 2,
                    line_end: 3,
                  },
                ],
              },
              impact: {
                claim: 'Customers are overbilled 1000x without any runtime exception.',
                citations: [
                  {
                    file_path: 'billing-service/src/main/java/BillingService.java',
                    line_start: 10,
                    line_end: 12,
                  },
                ],
              },
              why: {
                claim: 'JSON Schema checks field types, not physical unit semantics.',
                citations: [
                  {
                    file_path: 'billing-service/src/main/java/BillingService.java',
                    line_start: 10,
                    line_end: 12,
                  },
                ],
              },
              fix: {
                summary: 'Convert Wh to kWh in billing-service when unit is Wh.',
                steps: ['Divide energy by 1000 when unit equals "Wh"'],
                target_files: ['billing-service/src/main/java/BillingService.java'],
                requires_human_approval: true,
                citations: [
                  {
                    file_path: 'billing-service/src/main/java/BillingService.java',
                    line_start: 10,
                    line_end: 12,
                  },
                ],
              },
              confidence: 0.96,
              claims: [],
            },
          },
          evidence: [
            {
              id: 'ev1',
              findingId,
              filePath: 'charging-service/src/main/java/ChargingEventProducer.java',
              lineStart: 2,
              lineEnd: 3,
              serviceName: 'charging-service',
              role: 'producer',
              sourceKind: 'constant',
              detail: 'Emits energy=25000 with unit="Wh"',
            },
          ],
          createdAt: '2026-12-11T12:00:02Z',
          updatedAt: '2026-12-11T12:00:02Z',
        });
      }

      if (url.includes(`/projects/${projectId}/file-content`)) {
        return jsonResponse({
          projectId,
          filePath: 'charging-service/src/main/java/ChargingEventProducer.java',
          available: true,
          totalLines: 4,
          lines: [
            { lineNumber: 1, content: 'public class ChargingEventProducer {' },
            { lineNumber: 2, content: '  double energy = 25000.0;' },
            { lineNumber: 3, content: '  String unit = "Wh";' },
            { lineNumber: 4, content: '}' },
          ],
        });
      }

      if (url.endsWith(`/findings/${findingId}/tests`) && method === 'GET') {
        return jsonResponse(
          testGenerated
            ? [
                {
                  id: testId,
                  findingId,
                  findingStatus: testExecuted ? 'VERIFIED' : 'CANDIDATE',
                  externalTestId: 't1',
                  language: 'java_and_pytest',
                  junitFilename: 'UnitMismatchRegressionTest.java',
                  junitCode: 'class UnitMismatchRegressionTest { /* junit */ }',
                  contractTestFilename: 'test_unit_mismatch_contract.py',
                  contractTestCode: 'def test_wh_kwh(): assert 25000 != 25',
                  citations: [],
                  executed: testExecuted,
                  reproduced: testExecuted ? true : null,
                  resultingStatus: testExecuted ? 'VERIFIED' : null,
                  exitCode: testExecuted ? 0 : null,
                  timedOut: false,
                  sandboxImage: testExecuted ? 'neuroaudit-sandbox:latest' : null,
                  dockerFlags: testExecuted ? ['--rm', '--network=none', '--read-only'] : [],
                  stdout: testExecuted ? 'actual_bill=7500.0 expected_bill=7.5' : null,
                  stderr: null,
                  durationMs: testExecuted ? 310 : null,
                  createdAt: '2026-12-11T12:00:04Z',
                  executedAt: testExecuted ? '2026-12-11T12:00:05Z' : null,
                },
              ]
            : []
        );
      }

      if (url.endsWith(`/findings/${findingId}/generate-test`) && method === 'POST') {
        testGenerated = true;
        return jsonResponse(
          {
            id: testId,
            findingId,
            findingStatus: 'CANDIDATE',
            externalTestId: 't1',
            language: 'java_and_pytest',
            junitFilename: 'UnitMismatchRegressionTest.java',
            junitCode: 'class UnitMismatchRegressionTest { /* junit */ }',
            contractTestFilename: 'test_unit_mismatch_contract.py',
            contractTestCode: 'def test_wh_kwh(): assert 25000 != 25',
            citations: [],
            executed: false,
            reproduced: null,
            resultingStatus: null,
            exitCode: null,
            timedOut: false,
            sandboxImage: null,
            dockerFlags: [],
            stdout: null,
            stderr: null,
            durationMs: null,
            createdAt: '2026-12-11T12:00:04Z',
            executedAt: null,
          },
          201
        );
      }

      if (url.endsWith(`/tests/${testId}/execute`) && method === 'POST') {
        testExecuted = true;
        return jsonResponse({
          id: testId,
          findingId,
          findingStatus: 'VERIFIED',
          externalTestId: 't1',
          language: 'java_and_pytest',
          junitFilename: 'UnitMismatchRegressionTest.java',
          junitCode: 'class UnitMismatchRegressionTest { /* junit */ }',
          contractTestFilename: 'test_unit_mismatch_contract.py',
          contractTestCode: 'def test_wh_kwh(): assert 25000 != 25',
          citations: [],
          executed: true,
          reproduced: true,
          resultingStatus: 'VERIFIED',
          exitCode: 0,
          timedOut: false,
          sandboxImage: 'neuroaudit-sandbox:latest',
          dockerFlags: ['--rm', '--network=none', '--read-only'],
          stdout: 'actual_bill=7500.0 expected_bill=7.5',
          stderr: '',
          durationMs: 310,
          createdAt: '2026-12-11T12:00:04Z',
          executedAt: '2026-12-11T12:00:05Z',
        });
      }

      return jsonResponse({ message: `Unhandled mock: ${method} ${url}` }, 404);
    });

    vi.stubGlobal('fetch', fetchMock);

    render(<App />);

    // 1. Login
    fireEvent.change(screen.getByLabelText(/Username or Email/i), {
      target: { value: 'alice' },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: 'StrongPass123!' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign In to Dashboard/i }));

    await waitFor(() => {
      expect(screen.getByText(/Signed in as/i)).toBeInTheDocument();
    });

    // 2. Upload project ZIP
    fireEvent.click(screen.getByRole('button', { name: /New Project/i }));
    const fileInput = screen.getByLabelText(/Repository ZIP File/i);
    const zipFile = new File(['PK\x03\x04demo'], 'chargesphere-bug.zip', {
      type: 'application/zip',
    });
    fireEvent.change(fileInput, { target: { files: [zipFile] } });
    fireEvent.click(screen.getByRole('button', { name: /Upload Project/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'ChargeSphere Bug' })).toBeInTheDocument();
    });

    // 3. Run semantic audit -> finding + highlighted evidence + diagnosis render
    fireEvent.click(screen.getByRole('button', { name: /Run Semantic Audit/i }));

    await waitFor(
      () => {
        expect(
          screen.getByText('Semantic unit mismatch on EnergyConsumedEvent.energy (Wh vs kWh)')
        ).toBeInTheDocument();
      },
      { timeout: 3000 }
    );

    expect(screen.getAllByText('CRITICAL').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('CANDIDATE').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Human Approval Required/i)).toBeInTheDocument();

    // Evidence viewer highlights lines 2..3
    await waitFor(() => {
      expect(screen.getByText(/double energy = 25000\.0;/)).toBeInTheDocument();
    });
    const highlightedLines = document.querySelectorAll('[data-highlighted="true"]');
    expect(highlightedLines.length).toBe(2);

    // 4. Generate test and execute in sandbox -> flips status to VERIFIED
    fireEvent.click(screen.getByRole('button', { name: /Generate Test/i }));
    await waitFor(() => {
      expect(screen.getByText(/UnitMismatchRegressionTest\.java/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Execute in Sandbox/i }));
    await waitFor(() => {
      expect(screen.getByText(/VERIFIED — Mismatch Reproduced in Sandbox/)).toBeInTheDocument();
    });
    expect(screen.getByText('--network=none')).toBeInTheDocument();
    expect(screen.getByText(/actual_bill=7500\.0 expected_bill=7\.5/)).toBeInTheDocument();

    // 5. Dashboard v2: Architecture & RAG Trace tab
    fireEvent.click(screen.getByRole('button', { name: /Architecture & RAG Trace/i }));
    await waitFor(() => {
      expect(screen.getByRole('img', { name: 'Service Dependency Graph' })).toBeInTheDocument();
    });
    expect(screen.getByText('Severity Distribution')).toBeInTheDocument();
    expect(screen.getByText('RAG Retrieval & Grounding Trace')).toBeInTheDocument();
    expect(screen.getByText('charging-service Wh unit')).toBeInTheDocument();
    expect(screen.getByText('billing-service kWh calculation')).toBeInTheDocument();

    // 6. Dashboard v2: Project Health Report tab
    fireEvent.click(screen.getByRole('button', { name: /Health Report/i }));
    await waitFor(() => {
      expect(screen.getByText(/Project Health Report — ChargeSphere Bug/)).toBeInTheDocument();
    });
    expect(screen.getByText('Per-Service Risk Breakdown')).toBeInTheDocument();
    expect(screen.getByText('Actionable Audit Recommendations')).toBeInTheDocument();
  });
});
