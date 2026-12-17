import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '@/environments/environment';
import { Page } from '@/app/core/page';
import { EmailPayload, ProposedAction } from '@/app/core/agents/actions.service';

// Mirrors the API contract (tag "advisor" in /api/docs/).
const ADVISOR_URL = `${environment.apiUrl}/advisor`;

export type AdvisorConfidence = 'high' | 'medium' | 'low';

/** A fact computed by the application that the answer relies on. */
export interface AdvisorSource {
    number: number;
    topic: string;
    text: string;
    link_type: '' | 'client' | 'invoice';
    link_id: string;
}

export interface AdvisorExchange {
    id: string;
    kind: 'question' | 'reminder' | 'follow_up';
    question: string;
    invoice_id: string | null;
    follow_up_id: string | null;
    subject: string;
    answer: string;
    confidence: AdvisorConfidence;
    referral: boolean;
    referral_text: string;
    sources: AdvisorSource[];
    disclaimer: string;
    model_name: string;
    created_at: string;
}

export type ReminderChannel = 'whatsapp' | 'email';
export type ReminderTone = 'friendly' | 'firm';
export type FollowUpTone = 'friendly' | 'direct';

/** The financial and commercial advisor agent. Founders only. */
@Injectable({ providedIn: 'root' })
export class AdvisorService {
    private readonly http = inject(HttpClient);

    ask(question: string): Observable<AdvisorExchange> {
        return this.http.post<AdvisorExchange>(`${ADVISOR_URL}/questions/`, { question });
    }

    /** The current user's past questions, newest first. */
    history(page = 1): Observable<Page<AdvisorExchange>> {
        return this.http.get<Page<AdvisorExchange>>(`${ADVISOR_URL}/questions/`, { params: new HttpParams().set('page', page) });
    }

    /** A reminder draft the founder reviews and sends: the agent sends nothing. */
    draftReminder(invoiceId: string, channel: ReminderChannel, tone: ReminderTone): Observable<AdvisorExchange> {
        return this.http.post<AdvisorExchange>(`${ADVISOR_URL}/invoices/${invoiceId}/reminder/`, { channel, tone });
    }

    /** US-08: the message of a follow-up, drafted for the founder to send. */
    draftFollowUpMessage(followUpId: string, channel: ReminderChannel, tone: FollowUpTone): Observable<AdvisorExchange> {
        return this.http.post<AdvisorExchange>(`${ADVISOR_URL}/follow-ups/${followUpId}/message/`, { channel, tone });
    }

    /** US-07: the draft becomes an email waiting for the founder's validation. Nothing is sent yet. */
    proposeEmail(exchangeId: string, email: EmailPayload): Observable<ProposedAction> {
        return this.http.post<ProposedAction>(`${ADVISOR_URL}/exchanges/${exchangeId}/send-email/`, email);
    }
}
