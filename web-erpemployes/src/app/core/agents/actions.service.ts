import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '@/environments/environment';
import { Page } from '@/app/core/page';

// Mirrors the API contract (tag "agents", /agents/actions/ in /api/docs/).
const ACTIONS_URL = `${environment.apiUrl}/agents/actions`;

/** US-07: pending → approved | rejected, approved → executed. */
export type ActionStatus = 'pending' | 'approved' | 'rejected' | 'executed';

export interface EmailPayload {
    to: string;
    subject: string;
    body: string;
}

export interface AuditStep {
    event: 'proposed' | 'approved' | 'rejected' | 'executed' | 'failed';
    actor_name: string;
    detail: Record<string, unknown>;
    created_at: string;
}

export interface ProposedAction {
    id: string;
    agent: string;
    kind: 'send_email';
    status: ActionStatus;
    title: string;
    payload: EmailPayload;
    target_type: string;
    target_id: string;
    decided_at: string | null;
    rejection_reason: string;
    executed_at: string | null;
    attempts: number;
    /** Set when the send failed: the action stays approved and can be retried. */
    last_error: string;
    created_at: string;
    log: AuditStep[];
}

export const AUDIT_EVENT_LABELS: Record<AuditStep['event'], string> = {
    proposed: 'Préparée',
    approved: 'Validée',
    rejected: 'Rejetée',
    executed: 'Envoyée',
    failed: 'Échec de l’envoi'
};

/** Actions the agents prepared. Nothing leaves without the founder. Founders only. */
@Injectable({ providedIn: 'root' })
export class ActionsService {
    private readonly http = inject(HttpClient);

    list(status?: ActionStatus, page = 1): Observable<Page<ProposedAction>> {
        let params = new HttpParams().set('page', page);
        if (status) params = params.set('status', status);
        return this.http.get<Page<ProposedAction>>(`${ACTIONS_URL}/`, { params });
    }

    /** Approve (with the founder's last edits) and send. A failed send comes back approved with `last_error`. */
    approve(id: string, edits: { subject?: string; body?: string } = {}): Observable<ProposedAction> {
        return this.http.post<ProposedAction>(`${ACTIONS_URL}/${id}/approve/`, edits);
    }

    reject(id: string, reason = ''): Observable<ProposedAction> {
        return this.http.post<ProposedAction>(`${ACTIONS_URL}/${id}/reject/`, { reason });
    }

    retry(id: string): Observable<ProposedAction> {
        return this.http.post<ProposedAction>(`${ACTIONS_URL}/${id}/retry/`, {});
    }
}
