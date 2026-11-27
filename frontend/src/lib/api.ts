import type {
  EvidenceListResponse,
  ReportResponse,
  ResearchCancelResponse,
  ResearchCreateRequest,
  ResearchCreateResponse,
  ResearchDetailResponse,
  ResearchListResponse,
  ResearchPlanResponse,
  ResearchProgressResponse,
  SourceDetailResponse,
  SourceListResponse,
} from "@/types/api";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ||
  "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  title: string;

  constructor(status: number, title: string, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.title = title;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let title = `HTTP ${response.status}`;
    let detail = response.statusText || "Request failed";
    try {
      const problem = (await response.json()) as {
        title?: string;
        detail?: string;
      };
      if (problem.title) title = problem.title;
      if (problem.detail) detail = problem.detail;
    } catch {
      // Ignore JSON parse errors on non-JSON error bodies
    }
    throw new ApiError(response.status, title, detail);
  }

  return (await response.json()) as T;
}

export const apiClient = {
  createResearch(payload: ResearchCreateRequest): Promise<ResearchCreateResponse> {
    return request<ResearchCreateResponse>("/api/v1/research", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listResearch(page = 1, pageSize = 20, status?: string): Promise<ResearchListResponse> {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
    });
    if (status) params.set("status", status);
    return request<ResearchListResponse>(`/api/v1/research?${params.toString()}`);
  },

  getResearch(sessionId: string): Promise<ResearchDetailResponse> {
    return request<ResearchDetailResponse>(`/api/v1/research/${sessionId}`);
  },

  getProgress(sessionId: string): Promise<ResearchProgressResponse> {
    return request<ResearchProgressResponse>(`/api/v1/research/${sessionId}/progress`);
  },

  cancelResearch(sessionId: string): Promise<ResearchCancelResponse> {
    return request<ResearchCancelResponse>(`/api/v1/research/${sessionId}/cancel`, {
      method: "POST",
    });
  },

  getPlan(sessionId: string): Promise<ResearchPlanResponse> {
    return request<ResearchPlanResponse>(`/api/v1/research/${sessionId}/plan`);
  },

  getSources(sessionId: string, page = 1, pageSize = 50): Promise<SourceListResponse> {
    return request<SourceListResponse>(
      `/api/v1/research/${sessionId}/sources?page=${page}&page_size=${pageSize}`
    );
  },

  getSourceDetail(sessionId: string, sourceId: string): Promise<SourceDetailResponse> {
    return request<SourceDetailResponse>(
      `/api/v1/research/${sessionId}/sources/${sourceId}`
    );
  },

  getEvidence(sessionId: string, page = 1, pageSize = 50): Promise<EvidenceListResponse> {
    return request<EvidenceListResponse>(
      `/api/v1/research/${sessionId}/evidence?page=${page}&page_size=${pageSize}`
    );
  },

  getReport(sessionId: string): Promise<ReportResponse> {
    return request<ReportResponse>(`/api/v1/research/${sessionId}/report`);
  },
};
