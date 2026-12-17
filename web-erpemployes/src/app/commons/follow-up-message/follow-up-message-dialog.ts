import { Component, computed, effect, inject, input, output, signal, untracked } from '@angular/core';
import { Subscription } from 'rxjs';
import { FormsModule } from '@angular/forms';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { InputTextModule } from 'primeng/inputtext';
import { SelectButtonModule } from 'primeng/selectbutton';
import { TextareaModule } from 'primeng/textarea';
import { AdvisorService, FollowUpTone, ReminderChannel } from '@/app/core/advisor/advisor.service';
import { CrmService, FollowUp } from '@/app/core/crm/crm.service';
import { apiErrorMessage } from '@/app/core/api-errors';
import { mailtoUrl, whatsappUrl } from '@/app/core/messaging';
import { EmailActionPanel } from '@/app/commons/email-action/email-action-panel';

/**
 * US-08: the advisor drafts the message of a follow-up (prospecting, keeping
 * in touch). The founder edits it and sends it from WhatsApp or their email
 * app: the agent sends nothing. Founders only (the draft may use the account).
 */
@Component({
    selector: 'app-follow-up-message-dialog',
    standalone: true,
    imports: [FormsModule, ButtonModule, DialogModule, InputTextModule, SelectButtonModule, TextareaModule, EmailActionPanel],
    template: `
        <p-dialog [header]="'Message pour ' + (followUp()?.client_name ?? '')" [visible]="!!followUp()" (visibleChange)="!$event && closed.emit()" [modal]="true" [style]="{ width: '36rem' }" [breakpoints]="{ '640px': '95vw' }">
            @if (followUp(); as f) {
                <div class="flex flex-col gap-4">
                    <p class="!m-0 text-sm text-muted-color">Motif du suivi : {{ f.reason }}</p>
                    <div class="flex flex-wrap gap-4">
                        <div class="flex flex-col gap-2">
                            <span class="text-sm font-medium" id="fum-channel">Canal</span>
                            <p-selectbutton [options]="channelOptions" [ngModel]="channel()" (ngModelChange)="channel.set($event)" optionLabel="label" optionValue="value" [allowEmpty]="false" ariaLabelledBy="fum-channel" size="small" />
                        </div>
                        <div class="flex flex-col gap-2">
                            <span class="text-sm font-medium" id="fum-tone">Ton</span>
                            <p-selectbutton [options]="toneOptions" [ngModel]="tone()" (ngModelChange)="tone.set($event)" optionLabel="label" optionValue="value" [allowEmpty]="false" ariaLabelledBy="fum-tone" size="small" />
                        </div>
                    </div>
                    <div>
                        <p-button [label]="drafted() ? 'Rédiger à nouveau' : 'Rédiger le message'" icon="pi pi-sparkles" [outlined]="drafted()" [loading]="drafting()" (onClick)="draft(f)" />
                    </div>
                    @if (error()) {
                        <p class="!m-0 text-sm text-red-600" role="alert">{{ error() }}</p>
                    }
                    @if (drafted()) {
                        @if (channel() === 'email') {
                            <div class="flex flex-col gap-2">
                                <label for="fum-subject" class="text-sm font-medium">Objet</label>
                                <input pInputText id="fum-subject" [ngModel]="subject()" (ngModelChange)="subject.set($event)" />
                            </div>
                        }
                        <div class="flex flex-col gap-2">
                            <label for="fum-message" class="text-sm font-medium">Message (modifiable)</label>
                            <textarea pTextarea id="fum-message" [ngModel]="text()" (ngModelChange)="text.set($event)" rows="8" [autoResize]="true" class="w-full"></textarea>
                        </div>
                        <p class="!m-0 flex items-start gap-2 text-xs text-muted-color">
                            <i class="pi pi-info-circle mt-0.5" aria-hidden="true"></i>Brouillon rédigé par l'assistant à partir du motif et de l'historique du client. Relisez-le : rien n'est envoyé sans vous. Une fois envoyé, marquez le suivi comme
                            fait.
                        </p>
                        <div class="flex flex-wrap gap-2">
                            @if (channel() === 'whatsapp') {
                                <a pButton [href]="whatsappLink()" target="_blank" rel="noopener" severity="success"><i pButtonIcon class="pi pi-whatsapp"></i><span pButtonLabel>Ouvrir WhatsApp</span></a>
                            } @else {
                                <a pButton [href]="mailtoLink()"><i pButtonIcon class="pi pi-envelope"></i><span pButtonLabel>Ouvrir l'email</span></a>
                            }
                            <p-button [label]="copied() ? 'Copié' : 'Copier'" [icon]="copied() ? 'pi pi-check' : 'pi pi-copy'" [outlined]="true" (onClick)="copy()" />
                        </div>
                        @if (channel() === 'email' && draftChannel() === 'email' && exchangeId()) {
                            <app-email-action-panel [exchangeId]="exchangeId()!" [defaultTo]="email()" [subject]="subject()" [body]="text()" />
                        }
                    }
                </div>
            }
        </p-dialog>
    `
})
export class FollowUpMessageDialog {
    private readonly advisor = inject(AdvisorService);
    private readonly crm = inject(CrmService);

    /** The follow-up to write for; null closes the dialog. */
    readonly followUp = input<FollowUp | null>(null);
    readonly closed = output<void>();

    readonly channelOptions: { label: string; value: ReminderChannel }[] = [
        { label: 'WhatsApp', value: 'whatsapp' },
        { label: 'Email', value: 'email' }
    ];
    readonly toneOptions: { label: string; value: FollowUpTone }[] = [
        { label: 'Cordial', value: 'friendly' },
        { label: 'Direct', value: 'direct' }
    ];

    readonly channel = signal<ReminderChannel>('whatsapp');
    readonly tone = signal<FollowUpTone>('friendly');
    readonly subject = signal('');
    readonly text = signal('');
    readonly drafting = signal(false);
    readonly drafted = signal(false);
    readonly copied = signal(false);
    readonly error = signal('');
    private readonly phone = signal('');
    readonly email = signal('');
    /** The stored draft, which US-07 can send after validation. */
    readonly exchangeId = signal<string | null>(null);
    readonly draftChannel = signal<ReminderChannel | null>(null);
    // Cancelled when another follow-up opens: a late answer for client A must
    // never land in the dialog of client B (wrong recipient, A's account).
    private requests = new Subscription();

    readonly whatsappLink = computed(() => whatsappUrl(this.phone(), this.text()));
    readonly mailtoLink = computed(() => mailtoUrl(this.email(), this.subject(), this.text()));

    constructor() {
        // A new follow-up: start from a blank draft, on the channel planned for it.
        effect(() => {
            const f = this.followUp();
            untracked(() => (f ? this.reset(f) : this.cancelRequests()));
        });
    }

    draft(f: FollowUp): void {
        if (this.drafting()) return;
        this.drafting.set(true);
        this.error.set('');
        this.copied.set(false);
        const channel = this.channel();
        const request = this.advisor.draftFollowUpMessage(f.id, channel, this.tone()).subscribe({
            next: (draft) => {
                this.text.set(draft.answer);
                this.subject.set(draft.subject);
                this.exchangeId.set(draft.id);
                this.draftChannel.set(channel);
                this.drafted.set(true);
                this.drafting.set(false);
            },
            error: (error) => {
                this.error.set(apiErrorMessage(error));
                this.drafting.set(false);
            }
        });
        this.requests.add(request);
    }

    copy(): void {
        const text = this.channel() === 'email' && this.subject() ? `${this.subject()}\n\n${this.text()}` : this.text();
        if (!navigator.clipboard) {
            this.error.set('Copie impossible : sélectionnez le texte et copiez-le.');
            return;
        }
        navigator.clipboard.writeText(text).then(
            () => this.copied.set(true),
            () => this.error.set('Copie impossible : sélectionnez le texte et copiez-le.')
        );
    }

    private reset(f: FollowUp): void {
        this.cancelRequests();
        this.channel.set(f.channel === 'email' ? 'email' : 'whatsapp');
        this.tone.set('friendly');
        this.subject.set('');
        this.text.set('');
        this.drafted.set(false);
        this.exchangeId.set(null);
        this.draftChannel.set(null);
        this.copied.set(false);
        this.error.set('');
        this.phone.set('');
        this.email.set('');
        const request = this.crm.getClient(f.client_id).subscribe({
            next: (client) => {
                this.phone.set(client.phone);
                this.email.set(client.email);
            },
            error: () => undefined // Without contact details the founder picks the recipient.
        });
        this.requests.add(request);
    }

    private cancelRequests(): void {
        this.requests.unsubscribe();
        this.requests = new Subscription();
        this.drafting.set(false);
    }
}
