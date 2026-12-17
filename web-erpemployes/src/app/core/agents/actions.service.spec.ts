import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { environment } from '@/environments/environment';
import { ActionsService } from './actions.service';

const ACTIONS_URL = `${environment.apiUrl}/agents/actions`;

describe('ActionsService', () => {
    let service: ActionsService;
    let http: HttpTestingController;

    beforeEach(() => {
        TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
        service = TestBed.inject(ActionsService);
        http = TestBed.inject(HttpTestingController);
    });

    afterEach(() => http.verify());

    it('lists the actions waiting for validation', () => {
        service.list('pending').subscribe();
        const req = http.expectOne((r) => r.url === `${ACTIONS_URL}/`);
        expect(req.request.params.get('status')).toBe('pending');
        req.flush({ count: 0, next: null, previous: null, results: [] });
    });

    it('approves with the founder’s last edits', () => {
        service.approve('a1', { subject: 'Objet', body: 'Texte corrigé' }).subscribe();
        const req = http.expectOne(`${ACTIONS_URL}/a1/approve/`);
        expect(req.request.method).toBe('POST');
        expect(req.request.body).toEqual({ subject: 'Objet', body: 'Texte corrigé' });
        req.flush({});
    });

    it('rejects and retries by id', () => {
        service.reject('a1', 'Pas le bon ton').subscribe();
        expect(http.expectOne(`${ACTIONS_URL}/a1/reject/`).request.body).toEqual({ reason: 'Pas le bon ton' });
        service.retry('a2').subscribe();
        expect(http.expectOne(`${ACTIONS_URL}/a2/retry/`).request.method).toBe('POST');
    });
});
