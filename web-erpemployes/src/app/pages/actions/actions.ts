import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { SkeletonModule } from 'primeng/skeleton';
import { TagModule } from 'primeng/tag';
import { TextareaModule } from 'primeng/textarea';
import { forkJoin } from 'rxjs';
import { ActionsService, AUDIT_EVENT_LABELS, AuditStep, ProposedAction } from '@/app/core/agents/actions.service';
import { apiErrorMessage } from '@/app/core/api-errors';
import { EmptyState } from '@/app/commons/empty-state';
import { PageHeader } from '@/app/commons/page-header';

/** Text the founder may still change before validating, per pending action. */
interface Edit {
    subject: string;
    body: string;
}

/**
 * US-07 "Actions à valider": every email an agent prepared waits here until
 * the founder validates (possibly after editing it) or rejects it. Failed
 * sends can be retried. The journal of each action is read-only.
 */
@Component({
    selector: 'app-actions',
    standalone: true,
    imports: [DatePipe, FormsModule, ButtonModule, InputTextModule, SkeletonModule, TagModule, TextareaModule, EmptyState, PageHeader],
    template: `
        <app-page-header title="Actions à valider" subtitle="Ce que les agents ont préparé pour vous. Rien ne part sans votre validation." />

        @if (error()) {
            <p class="!mb-4 text-sm text-red-600" role="alert">{{ error() }}</p>
        }

        @if (loading()) {
            <div class="card flex flex-col gap-3" aria-busy="true"><p-skeleton height="6rem" /><p-skeleton height="6rem" /></div>
        } @else {
            <section class="flex flex-col gap-4" aria-labelledby="pending-title">
                <h2 id="pending-title" class="!m-0 !text-lg !font-semibold">En attente ({{ pending().length }})</h2>
                @for (a of pending(); track a.id) {
                    <article class="card !mb-0 flex flex-col gap-3">
                        <header class="flex flex-wrap items-start justify-between gap-2">
                            <div class="min-w-0">
                                <h3 class="!m-0 !text-base !font-semibold">{{ a.title }}</h3>
                                <p class="!m-0 text-xs text-muted-color">Préparé le {{ a.created_at | date: 'd MMM y, HH:mm' }} · à {{ a.payload.to }}</p>
                            </div>
                            <p-tag value="En attente" severity="warn" />
                        </header>
                        <div class="flex flex-col gap-2">
                            <label [for]="'subject-' + a.id" class="text-sm font-medium">Objet</label>
                            <input pInputText [id]="'subject-' + a.id" [(ngModel)]="edits[a.id].subject" />
                        </div>
                        <div class="flex flex-col gap-2">
                            <label [for]="'body-' + a.id" class="text-sm font-medium">Message (modifiable)</label>
                            <textarea pTextarea [id]="'body-' + a.id" [(ngModel)]="edits[a.id].body" rows="6" [autoResize]="true" class="w-full"></textarea>
                        </div>
                        <div class="flex flex-wrap justify-end gap-2">
                            <p-button label="Rejeter" icon="pi pi-times" severity="secondary" [outlined]="true" [disabled]="busy() === a.id" (onClick)="reject(a)" />
                            <p-button label="Valider et envoyer" icon="pi pi-send" [loading]="busy() === a.id" [disabled]="!edits[a.id].subject.trim() || !edits[a.id].body.trim()" (onClick)="approve(a)" />
                        </div>
                    </article>
                } @empty {
                    <app-empty-state icon="pi-check-circle" title="Rien à valider." text="Les emails préparés par l'assistant (relances, messages de suivi) attendront ici votre validation." />
                }
            </section>

            @if (failed().length) {
                <section class="mt-8 flex flex-col gap-4" aria-labelledby="failed-title">
                    <h2 id="failed-title" class="!m-0 !text-lg !font-semibold">Validées, pas encore envoyées ({{ failed().length }})</h2>
                    @for (a of failed(); track a.id) {
                        <article class="card !mb-0 flex flex-wrap items-center justify-between gap-3">
                            <div class="min-w-0">
                                <h3 class="!m-0 !text-base !font-semibold">{{ a.title }}</h3>
                                @if (a.last_error) {
                                    <p class="!m-0 text-sm text-red-600">{{ a.last_error }} ({{ a.attempts }} essai{{ a.attempts > 1 ? 's' : '' }})</p>
                                } @else {
                                    <p class="!m-0 text-sm text-muted-color">L'envoi n'a pas abouti. Vous pouvez le relancer.</p>
                                }
                            </div>
                            <p-button label="Réessayer" icon="pi pi-refresh" [outlined]="true" [loading]="busy() === a.id" (onClick)="retry(a)" />
                        </article>
                    }
                </section>
            }

            <section class="mt-8 flex flex-col gap-3" aria-labelledby="history-title">
                <h2 id="history-title" class="!m-0 !text-lg !font-semibold">Historique</h2>
                @if (truncated()) {
                    <p class="!m-0 text-xs text-muted-color">Seules les 25 actions les plus récentes de chaque état sont affichées.</p>
                }
                @for (a of history(); track a.id) {
                    <details class="card !mb-0 text-sm">
                        <summary class="flex cursor-pointer flex-wrap items-center gap-2">
                            <p-tag [value]="a.status === 'executed' ? 'Envoyée' : 'Rejetée'" [severity]="a.status === 'executed' ? 'success' : 'secondary'" />
                            <span class="font-medium">{{ a.title }}</span>
                            <span class="text-xs text-muted-color">{{ a.executed_at ?? a.decided_at | date: 'd MMM y, HH:mm' }}</span>
                        </summary>
                        <div class="mt-3 flex flex-col gap-3">
                            <div class="rounded-lg bg-surface-50 p-3 dark:bg-surface-800">
                                <div class="text-xs text-muted-color">À {{ a.payload.to }} · {{ a.payload.subject }}</div>
                                <div class="mt-1" style="white-space: pre-line">{{ a.payload.body }}</div>
                            </div>
                            <ol class="m-0 flex list-none flex-col gap-1 p-0" aria-label="Journal">
                                @for (step of a.log; track step.created_at) {
                                    <li class="text-xs text-muted-color">{{ step.created_at | date: 'd MMM y, HH:mm:ss' }} · {{ label(step) }}{{ step.actor_name ? ' par ' + step.actor_name : '' }}</li>
                                }
                            </ol>
                        </div>
                    </details>
                } @empty {
                    <p class="!m-0 text-sm text-muted-color">Aucune action traitée pour l'instant.</p>
                }
            </section>
        }
    `
})
export class Actions implements OnInit {
    private readonly actions = inject(ActionsService);

    readonly pending = signal<ProposedAction[]>([]);
    readonly failed = signal<ProposedAction[]>([]);
    readonly history = signal<ProposedAction[]>([]);
    readonly loading = signal(true);
    readonly busy = signal<string | null>(null);
    readonly error = signal('');
    /** Only the 25 most recent of each state are shown. */
    readonly truncated = signal(false);
    edits: Record<string, Edit> = {};

    ngOnInit(): void {
        this.load();
    }

    label(step: AuditStep): string {
        const reason = step.event === 'rejected' && step.detail['reason'] ? ` (${step.detail['reason']})` : '';
        const error = step.event === 'failed' && step.detail['error'] ? ` : ${step.detail['error']}` : '';
        return AUDIT_EVENT_LABELS[step.event] + reason + error;
    }

    approve(a: ProposedAction): void {
        this.run(a, this.actions.approve(a.id, this.edits[a.id]));
    }

    reject(a: ProposedAction): void {
        this.run(a, this.actions.reject(a.id));
    }

    retry(a: ProposedAction): void {
        this.run(a, this.actions.retry(a.id));
    }

    load(): void {
        forkJoin({
            pending: this.actions.list('pending'),
            approved: this.actions.list('approved'),
            executed: this.actions.list('executed'),
            rejected: this.actions.list('rejected')
        }).subscribe({
            next: ({ pending, approved, executed, rejected }) => {
                this.edits = Object.fromEntries(pending.results.map((a) => [a.id, { subject: a.payload.subject, body: a.payload.body }]));
                this.pending.set(pending.results);
                // Approved but not executed: the send failed or was interrupted.
                this.failed.set(approved.results);
                this.truncated.set(pending.count > pending.results.length || executed.count > executed.results.length || rejected.count > rejected.results.length);
                const done = [...executed.results, ...rejected.results];
                this.history.set(done.sort((x, y) => (y.executed_at ?? y.decided_at ?? '').localeCompare(x.executed_at ?? x.decided_at ?? '')));
                this.loading.set(false);
            },
            error: (error) => {
                this.error.set(apiErrorMessage(error));
                this.loading.set(false);
            }
        });
    }

    private run(a: ProposedAction, request: ReturnType<ActionsService['retry']>): void {
        if (this.busy()) return;
        this.busy.set(a.id);
        this.error.set('');
        request.subscribe({
            next: (result) => {
                this.busy.set(null);
                if (result.status === 'approved' && result.last_error) this.error.set(`L'envoi a échoué : ${result.last_error}. Réessayez plus bas.`);
                this.load();
            },
            error: (error) => {
                this.busy.set(null);
                this.error.set(apiErrorMessage(error));
                this.load();
            }
        });
    }
}
