from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import case, extract, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, ValidationError
from app.core.year_lock import ensure_open
from app.domain.charge_message import CHARGE_VARIABLES, DEFAULT_CHARGE_MESSAGE
from app.domain.delinquency import (
    OUT_MARKER,
    FeeMark,
    amount_due,
    is_delinquent,
    is_paid,
    month_state,
    months_owed,
    reference_months,
)
from app.models.audit import AuditLog
from app.models.enums import PlayerType
from app.models.finance import CashEntry, CashKind, CollectionItem, FinanceCollection, MonthlyFee
from app.models.player import Player
from app.models.round import Attendance, AttendanceStatus, Round, RoundStatus
from app.models.user import User
from app.repositories.settings_repo import SettingsRepository
from app.schemas.finance import (
    DailyItem,
    DailyOverview,
    DailyRound,
    DailyWaived,
    CashEntryIn,
    ChargeMessageIn,
    ChargeMessageOut,
    ChargeOut,
    ChargeVariable,
    DelinquentOut,
    CollectionIn,
    CollectionItemIn,
    CollectionItemUpdate,
    FeeCellIn,
    FeeCellOut,
    FeeRow,
    FinanceConfig,
    FinanceOverview,
    MonthSummary,
    MyFinanceOut,
    MyMonth,
    TransparencyExpense,
    TransparencyOut,
    TransparencyPlayer,
)
from app.services import audit_service

ZERO = Decimal("0.00")
TZ = ZoneInfo("America/Sao_Paulo")


def today_local() -> date:
    """Data de hoje no fuso da pelada (a regra de inadimplência olha o mês atual e o anterior)."""
    return datetime.now(TZ).date()


def month_key(m: date) -> str:
    return m.strftime("%Y-%m")


class FinanceService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.settings = SettingsRepository(session)

    # ---------- Configuração ----------
    async def get_config(self) -> FinanceConfig:
        return FinanceConfig.model_validate(await self.settings.get_current())

    async def update_config(self, data: FinanceConfig, actor: User) -> FinanceConfig:
        current = await self.settings.get_current()
        before = FinanceConfig.model_validate(current).model_dump(mode="json")
        old_daily = current.daily_fee
        for key, value in data.model_dump().items():
            if value is not None or key == "finance_opening_month":  # a diária ausente mantém o valor
                setattr(current, key, value)
        out = FinanceConfig.model_validate(current)
        if out.daily_fee is not None and out.daily_fee != old_daily:
            # diárias ainda não pagas de rodadas abertas passam a valer o novo valor (as pagas não mudam)
            open_rounds = select(Round.id).where(Round.status.in_([RoundStatus.ABERTA, RoundStatus.FECHADA]))
            await self.session.execute(
                update(Attendance)
                .where(Attendance.paid_at.is_(None), Attendance.fee_amount.is_not(None),
                       Attendance.round_id.in_(open_rounds))
                .values(fee_amount=out.daily_fee)
            )
        await audit_service.record(
            self.session, user_id=actor.id, action="UPDATE", entity="finance_config", entity_id=1,
            before=before, after=out.model_dump(mode="json"),
        )
        await self.session.commit()
        return out

    # ---------- Visão geral ----------
    async def overview(self, year: int) -> FinanceOverview:
        config = await self.get_config()
        months = [date(year, m, 1) for m in range(1, 13)]

        fees = list(
            await self.session.scalars(select(MonthlyFee).where(extract("year", MonthlyFee.month) == year))
        )
        entries = list(
            await self.session.scalars(select(CashEntry).where(extract("year", CashEntry.month) == year))
        )
        player_ids = {f.player_id for f in fees}
        players = list(
            await self.session.scalars(
                select(Player).where(
                    # quem tem lançamento no ano + todos os ativos (mensalistas e diaristas, em blocos separados)
                    (Player.id.in_(player_ids)) | Player.active.is_(True)
                )
            )
        )

        cells: dict[int, dict[str, FeeCellOut]] = defaultdict(dict)
        for f in fees:
            cells[f.player_id][month_key(f.month)] = FeeCellOut(amount=f.amount, marker=f.marker, settled=f.settled)

        # Ordem: mensalistas, diaristas e isentos; em cada grupo, quem tem pagamento no ano primeiro, depois por nome
        first_paid = {pid: min(c) for pid, c in cells.items()}
        order = list(PlayerType)
        players.sort(key=lambda p: (order.index(p.type), p.id not in first_paid, p.display_name.casefold()))
        overdue = await self.delinquency()
        ref_months = list(reference_months(today_local()))
        rows = [
            FeeRow(
                player_id=p.id,
                name=p.display_name,
                type=p.type.value,
                active=p.active,
                cells=cells.get(p.id, {}),
                total=sum((c.amount or ZERO for c in cells.get(p.id, {}).values()), ZERO),
                # só mensalista é inadimplente: diarista paga por dia, no caixa
                delinquent=p.type == PlayerType.MENSALISTA and p.id in overdue,
                months_due=ref_months if p.type == PlayerType.MENSALISTA and p.id in overdue else [],
            )
            for p in players
        ]

        daily_paid = await self.daily_paid_by_month(year)
        summary = []
        for m in months:
            fee_total = sum((f.amount or ZERO for f in fees if f.month == m), ZERO)
            # entradas = lançamentos de caixa + diárias antecipadas já pagas (calculadas das presenças)
            income = sum((e.amount for e in entries if e.month == m and e.kind == CashKind.ENTRADA), ZERO)
            income += daily_paid.get(m, ZERO)
            expenses = sum((e.amount for e in entries if e.month == m and e.kind == CashKind.SAIDA), ZERO)
            summary.append(
                MonthSummary(
                    month=m,
                    fees=fee_total,
                    income=income,
                    expenses=expenses,
                    net=fee_total + income - expenses,
                    paid_count=sum(1 for f in fees if f.month == m and f.amount),
                )
            )

        return FinanceOverview(
            year=year,
            months=months,
            rows=rows,
            summary=summary,
            config=config,
            balance=await self.balance(config),
            year_total=sum((s.fees + s.income for s in summary), ZERO),
            reference_months=ref_months,
            delinquent_count=len(overdue),
            to_charge_count=len(await self.owing()),
        )

    # ---------- Portal da transparência ----------
    async def transparency(self, year: int) -> TransparencyOut:
        """Resumo do caixa, despesas e situação dos mensalistas ativos (só estados, sem valores)."""
        overview = await self.overview(year)
        fee = overview.config.monthly_fee
        now = month_key(today_local())
        ref = {month_key(m) for m in reference_months(today_local())}
        players = []
        for row in overview.rows:
            if row.type != PlayerType.MENSALISTA.value or not row.active:
                continue
            first = min(row.cells, default=None)  # antes do 1º lançamento ele não era do grupo
            states = {}
            for m in overview.months:
                key = month_key(m)
                c = row.cells.get(key)
                state = month_state(FeeMark(c.amount, c.settled, c.marker) if c else None, fee)
                if state == "empty":
                    # como em "Minha área": os 2 meses de referência sempre contam (regra de cobrança)
                    before_first = (first is None or key < first) and key not in ref
                    state = "future" if key > now else "none" if before_first else "open" if key == now else "late"
                states[key] = state
            players.append(TransparencyPlayer(name=row.name, months=states))
        expenses = [
            TransparencyExpense(month=e.month, category=e.category, description=e.description, amount=e.amount)
            for e in await self.list_entries(year) if e.kind == CashKind.SAIDA
        ]
        return TransparencyOut(
            year=year,
            months=overview.months,
            balance=overview.balance,
            year_income=overview.year_total,
            year_expenses=sum((s.expenses for s in overview.summary), ZERO),
            summary=overview.summary,
            expenses=expenses,
            players=sorted(players, key=lambda p: p.name.casefold()),
        )

    # ---------- Inadimplência ----------
    async def delinquency(self) -> dict[int, list[FeeMark | None]]:
        """Mensalistas ativos sem pagar o mês atual nem o anterior → {player_id: valores pagos nos 2 meses}."""
        fee = (await self.get_config()).monthly_fee
        return {pid: a for pid, a in (await self._reference_payments()).items() if is_delinquent(a, fee)}

    async def owing(self) -> dict[int, list[FeeMark | None]]:
        """Mensalistas ativos com pelo menos um dos dois meses de referência em aberto (para cobrar)."""
        fee = (await self.get_config()).monthly_fee
        months = list(reference_months(today_local()))
        return {pid: a for pid, a in (await self._reference_payments()).items() if months_owed(months, a, fee)}

    async def _reference_payments(self) -> dict[int, list[FeeMark | None]]:
        """{player_id: células do (mês anterior, mês atual)} de cada mensalista ativo (None = vazio)."""
        months = reference_months(today_local())
        players = list(await self.session.scalars(
            select(Player.id).where(Player.type == PlayerType.MENSALISTA, Player.active.is_(True))
        ))
        if not players:
            return {}
        paid = {
            (f.player_id, f.month): f.mark
            for f in await self.session.scalars(
                select(MonthlyFee).where(MonthlyFee.player_id.in_(players), MonthlyFee.month.in_(months))
            )
        }
        return {pid: [paid.get((pid, m)) for m in months] for pid in players}

    async def delinquents(self, include_partial: bool = False) -> list[DelinquentOut]:
        """Inadimplentes (devem os 2 meses). Com `include_partial`, também quem deve só 1 dos 2 (lista "Para cobrar")."""
        fee = (await self.get_config()).monthly_fee
        overdue = await (self.owing() if include_partial else self.delinquency())
        months = list(reference_months(today_local()))
        players = list(await self.session.scalars(select(Player).where(Player.id.in_(overdue)))) if overdue else []
        charged = await self._last_charges([p.id for p in players])
        out = [
            DelinquentOut(player_id=p.id, name=p.display_name, phone=p.phone, whatsapp_opt_in=p.whatsapp_opt_in,
                          months_due=months_owed(months, overdue[p.id], fee), amount_due=amount_due(overdue[p.id], fee),
                          delinquent=is_delinquent(overdue[p.id], fee),
                          last_charged_at=charged.get(p.id, (None, None))[0],
                          last_charged_by=charged.get(p.id, (None, None))[1])
            for p in players
        ]
        return sorted(out, key=lambda d: d.name.casefold())

    async def _last_charges(self, player_ids: list[int]) -> dict[int, tuple[datetime, str | None]]:
        """Última cobrança registrada de cada jogador (auditoria, entity="charge") e quem cobrou."""
        if not player_ids:
            return {}
        rows = (await self.session.execute(
            select(AuditLog.entity_id, AuditLog.created_at, User.name)
            .outerjoin(User, User.id == AuditLog.user_id)
            .where(AuditLog.entity == "charge", AuditLog.entity_id.in_([str(i) for i in player_ids]))
            .order_by(AuditLog.created_at.desc())
        )).all()
        last: dict[int, tuple[datetime, str | None]] = {}
        for entity_id, at, name in rows:
            last.setdefault(int(entity_id), (at, name.split()[0] if name else None))
        return last

    async def charge(self, player_id: int, actor: User) -> ChargeOut:
        """Registra que `actor` abriu a cobrança no WhatsApp (o envio sai do aparelho dele)."""
        overdue = await self.owing()
        if player_id not in overdue:
            raise ValidationError("Este jogador está com as mensalidades em dia")
        fee = (await self.get_config()).monthly_fee
        months = [m.isoformat() for m in months_owed(list(reference_months(today_local())), overdue[player_id], fee)]
        await audit_service.record(
            self.session, user_id=actor.id, action="CHARGE", entity="charge", entity_id=player_id,
            after={"months": months, "amount": str(amount_due(overdue[player_id], fee))},
        )
        await self.session.commit()
        return ChargeOut(player_id=player_id, charged_at=datetime.now(TZ), charged_by=actor.name.split()[0])

    async def my_finance(self, user: User, year: int) -> MyFinanceOut:
        """Mensalidades do jogador vinculado ao usuário, mês a mês, e o que está em aberto agora."""
        config = await self.get_config()
        fee = config.monthly_fee
        player = await self.session.get(Player, user.player_id) if user.player_id else None
        if player is None:
            return MyFinanceOut(has_player=False, year=year, monthly_fee=fee)
        fees = {f.month: f for f in await self.session.scalars(select(MonthlyFee).where(MonthlyFee.player_id == player.id))}
        first = min((m for m, f in fees.items() if f.amount is not None), default=None)
        today = today_local().replace(day=1)
        ref = list(reference_months(today_local()))
        mensalista = player.type == PlayerType.MENSALISTA and player.active

        def status(month: date) -> str:
            f = fees.get(month)
            if is_paid(f.mark if f else None, fee):
                return "paid"
            if f and f.mark.is_out:
                return "out"
            if f and f.amount:
                return "partial"
            if month > today:
                return "future"
            if not mensalista or ((first is None or month < first) and month not in ref):
                return "none"
            return "open" if month == today else "late"

        months = []
        for n in range(1, 13):
            m = date(year, n, 1)
            f = fees.get(m)
            months.append(MyMonth(month=m, amount=f.amount if f else None, marker=f.marker if f else None,
                                  settled=f.settled if f else False, status=status(m)))
        amounts = [fees[m].mark if m in fees else None for m in ref]
        due = months_owed(ref, amounts, fee) if mensalista else []
        current = await SettingsRepository(self.session).get_current()
        return MyFinanceOut(
            has_player=True, player_name=player.display_name, type=player.type.value, year=year, monthly_fee=fee,
            months=months,
            total_paid=sum((f.amount for m, f in fees.items() if m.year == year and f.amount), ZERO),
            months_due=due, amount_due=amount_due(amounts, fee) if due else ZERO, pix_key=current.pix_key,
        )

    async def charge_message(self) -> ChargeMessageOut:
        current = await SettingsRepository(self.session).get_current()
        return ChargeMessageOut(
            message=current.charge_message or DEFAULT_CHARGE_MESSAGE,
            pix_key=current.pix_key,
            is_default=not current.charge_message,
            default_message=DEFAULT_CHARGE_MESSAGE,
            variables=[ChargeVariable(name=k, description=v) for k, v in CHARGE_VARIABLES.items()],
        )

    async def set_charge_message(self, data: ChargeMessageIn, actor: User) -> ChargeMessageOut:
        current = await SettingsRepository(self.session).get_current()
        before = {"charge_message": current.charge_message, "pix_key": current.pix_key}
        current.charge_message = None if data.message == DEFAULT_CHARGE_MESSAGE else data.message
        current.pix_key = (data.pix_key or "").strip() or None
        await audit_service.record(self.session, user_id=actor.id, action="UPDATE", entity="charge_message",
                                   entity_id="1", before=before,
                                   after={"charge_message": current.charge_message, "pix_key": current.pix_key})
        await self.session.commit()
        return await self.charge_message()

    async def balance(self, config: FinanceConfig | None = None, until: date | None = None) -> Decimal:
        """Saldo = saldo inicial + (mensalidades + entradas − saídas) a partir do mês de abertura.

        `until`: saldo até esse dia (inclusive), usado no fechamento do ano. Antes do mês de abertura o saldo é 0."""
        config = config or await self.get_config()
        start = config.finance_opening_month or date(1900, 1, 1)
        if until is not None and until < start:
            return ZERO
        fee_q = select(func.coalesce(func.sum(MonthlyFee.amount), 0)).where(MonthlyFee.month >= start)
        signed = func.sum(case((CashEntry.kind == CashKind.ENTRADA, CashEntry.amount), else_=-CashEntry.amount))
        entry_q = select(func.coalesce(signed, 0)).where(CashEntry.month >= start)
        daily_q = (
            select(func.coalesce(func.sum(Attendance.fee_amount), 0))
            .join(Round, Round.id == Attendance.round_id)
            .where(Attendance.paid_at.is_not(None), Attendance.status == AttendanceStatus.CONFIRMADO,
                   Round.date >= start)
        )
        if until is not None:
            fee_q = fee_q.where(MonthlyFee.month <= until)
            entry_q = entry_q.where(CashEntry.month <= until)
            daily_q = daily_q.where(Round.date <= until)
        fees = await self.session.scalar(fee_q)
        entries = await self.session.scalar(entry_q)
        daily = await self.session.scalar(daily_q)
        return (config.finance_opening_balance + Decimal(fees) + Decimal(entries) + Decimal(daily)).quantize(
            Decimal("0.01"))

    # ---------- Diárias (diaristas pagam antes, por rodada) ----------
    async def daily_paid_by_month(self, year: int) -> dict[date, Decimal]:
        rows = await self.session.execute(
            select(extract("month", Round.date), func.coalesce(func.sum(Attendance.fee_amount), 0))
            .join(Round, Round.id == Attendance.round_id)
            .where(extract("year", Round.date) == year, Attendance.paid_at.is_not(None),
                   Attendance.status == AttendanceStatus.CONFIRMADO)
            .group_by(extract("month", Round.date))
        )
        return {date(year, int(m), 1): Decimal(total) for m, total in rows.all()}

    async def daily_overview(self, month: date) -> DailyOverview:
        start = month.replace(day=1)
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        rows = (await self.session.execute(
            select(Round, Attendance, Player)
            .join(Attendance, Attendance.round_id == Round.id)
            .join(Player, Player.id == Attendance.player_id)
            .where(Round.date >= start, Round.date < end, Attendance.status == AttendanceStatus.CONFIRMADO,
                   Player.type == PlayerType.DIARISTA)
            .order_by(Round.date.desc(), Player.name)
        )).all()
        rounds: dict[int, DailyRound] = {}
        for rnd, att, player in rows:
            dr = rounds.setdefault(rnd.id, DailyRound(round_id=rnd.id, date=rnd.date, status=rnd.status.value,
                                                       items=[], expected=ZERO, received=ZERO))
            if att.fee_amount:
                paid = att.paid_at is not None
                dr.items.append(DailyItem(player_id=player.id, name=player.display_name, amount=att.fee_amount,
                                          paid=paid, paid_at=att.paid_at, phone=player.phone,
                                          whatsapp_opt_in=player.whatsapp_opt_in))
                dr.expected += att.fee_amount
                if paid:
                    dr.received += att.fee_amount
            elif att.role == "GOLEIRO":
                dr.free_goalkeepers.append(player.display_name)
            else:
                dr.waived.append(DailyWaived(player_id=player.id, name=player.display_name))
        expected = sum((r.expected for r in rounds.values()), ZERO)
        received = sum((r.received for r in rounds.values()), ZERO)
        return DailyOverview(month=start, rounds=list(rounds.values()), expected=expected, received=received,
                             pending=expected - received)

    # ---------- Mensalidades ----------
    async def set_fee(self, data: FeeCellIn, actor: User) -> FeeCellOut | None:
        ensure_open(data.month, actor)
        if await self.session.get(Player, data.player_id) is None:
            raise NotFoundError("Jogador não encontrado")
        fee = await self.session.scalar(
            select(MonthlyFee).where(MonthlyFee.player_id == data.player_id, MonthlyFee.month == data.month)
        )
        before = {"amount": str(fee.amount) if fee and fee.amount is not None else None,
                  "marker": fee.marker if fee else None, "settled": fee.settled if fee else False}
        marker = (data.marker or "").strip() or None
        if data.settled and not data.amount:
            raise ValidationError("Informe o valor pago para marcar como quitado")
        if FeeMark(marker=marker).is_out:
            if data.amount is not None:
                raise ValidationError('"F" (fora) não leva valor: limpe o valor ou a anotação')
            marker = OUT_MARKER  # normaliza "f" → "F"
        if data.amount is None and marker is None:
            if fee:
                await self.session.delete(fee)
            result = None
        else:
            if fee is None:
                fee = MonthlyFee(player_id=data.player_id, month=data.month)
                self.session.add(fee)
            fee.amount, fee.marker, fee.settled = data.amount, marker, data.settled
            result = FeeCellOut(amount=data.amount, marker=marker, settled=data.settled)
        await audit_service.record(
            self.session, user_id=actor.id, action="UPDATE", entity="monthly_fee",
            entity_id=f"{data.player_id}:{month_key(data.month)}",
            before=before, after={"amount": str(data.amount) if data.amount is not None else None, "marker": marker,
                                  "settled": data.settled},
        )
        await self.session.commit()
        return result

    # ---------- Caixa ----------
    async def list_entries(self, year: int) -> list[CashEntry]:
        return list(
            await self.session.scalars(
                select(CashEntry)
                .where(extract("year", CashEntry.month) == year)
                .order_by(CashEntry.month.desc(), CashEntry.id.desc())
            )
        )

    async def create_entry(self, data: CashEntryIn, actor: User) -> CashEntry:
        ensure_open(data.month, actor)
        entry = CashEntry(**data.model_dump())
        self.session.add(entry)
        await self.session.flush()
        await audit_service.record(
            self.session, user_id=actor.id, action="CREATE", entity="cash_entry", entity_id=entry.id,
            after=audit_service.snapshot(entry),
        )
        await self.session.commit()
        return entry

    async def update_entry(self, entry_id: int, data: CashEntryIn, actor: User) -> CashEntry:
        entry = await self._entry(entry_id)
        ensure_open(entry.month, actor)
        ensure_open(data.month, actor)
        before = audit_service.snapshot(entry)
        for k, v in data.model_dump().items():
            setattr(entry, k, v)
        await audit_service.record(
            self.session, user_id=actor.id, action="UPDATE", entity="cash_entry", entity_id=entry.id,
            before=before, after=audit_service.snapshot(entry),
        )
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def delete_entry(self, entry_id: int, actor: User) -> None:
        entry = await self._entry(entry_id)
        ensure_open(entry.month, actor)
        await audit_service.record(
            self.session, user_id=actor.id, action="DELETE", entity="cash_entry", entity_id=entry.id,
            before=audit_service.snapshot(entry),
        )
        await self.session.delete(entry)
        await self.session.commit()

    async def _entry(self, entry_id: int) -> CashEntry:
        entry = await self.session.get(CashEntry, entry_id)
        if entry is None:
            raise NotFoundError("Lançamento não encontrado")
        return entry

    # ---------- Cobranças avulsas ----------
    async def list_collections(self) -> list[FinanceCollection]:
        return list(await self.session.scalars(select(FinanceCollection).order_by(FinanceCollection.id.desc())))

    async def create_collection(self, data: CollectionIn, actor: User) -> FinanceCollection:
        col = FinanceCollection(**data.model_dump())
        self.session.add(col)
        await self.session.flush()
        await audit_service.record(
            self.session, user_id=actor.id, action="CREATE", entity="collection", entity_id=col.id,
            after=data.model_dump(mode="json"),
        )
        await self.session.commit()
        return await self._collection(col.id)

    async def delete_collection(self, collection_id: int, actor: User) -> None:
        col = await self._collection(collection_id)
        await audit_service.record(
            self.session, user_id=actor.id, action="DELETE", entity="collection", entity_id=col.id,
            before={"title": col.title, "items": [i.name for i in col.items]},
        )
        await self.session.delete(col)
        await self.session.commit()

    async def add_item(self, collection_id: int, data: CollectionItemIn, actor: User) -> FinanceCollection:
        col = await self._collection(collection_id)
        if data.player_id is not None and await self.session.get(Player, data.player_id) is None:
            raise NotFoundError("Jogador não encontrado")
        item = CollectionItem(
            collection_id=col.id, name=data.name.strip(), player_id=data.player_id,
            amount=data.amount if data.amount is not None else col.amount_per_person, paid=data.paid,
        )
        self.session.add(item)
        await self.session.flush()
        await audit_service.record(
            self.session, user_id=actor.id, action="CREATE", entity="collection_item", entity_id=item.id,
            after=audit_service.snapshot(item),
        )
        await self.session.commit()
        return await self._collection(col.id)

    async def update_item(self, item_id: int, data: CollectionItemUpdate, actor: User) -> FinanceCollection:
        item = await self.session.get(CollectionItem, item_id)
        if item is None:
            raise NotFoundError("Item não encontrado")
        before = audit_service.snapshot(item)
        changes = data.model_dump(exclude_unset=True)
        if "player_id" in changes and changes["player_id"] is not None:
            if await self.session.get(Player, changes["player_id"]) is None:
                raise NotFoundError("Jogador não encontrado")
        for k, v in changes.items():
            if k in ("paid", "amount", "name") and v is None:
                raise ValidationError(f"Campo '{k}' não pode ser nulo")
            setattr(item, k, v)
        await audit_service.record(
            self.session, user_id=actor.id, action="UPDATE", entity="collection_item", entity_id=item.id,
            before=before, after=audit_service.snapshot(item),
        )
        await self.session.commit()
        return await self._collection(item.collection_id)

    async def delete_item(self, item_id: int, actor: User) -> FinanceCollection:
        item = await self.session.get(CollectionItem, item_id)
        if item is None:
            raise NotFoundError("Item não encontrado")
        collection_id = item.collection_id
        await audit_service.record(
            self.session, user_id=actor.id, action="DELETE", entity="collection_item", entity_id=item.id,
            before=audit_service.snapshot(item),
        )
        await self.session.delete(item)
        await self.session.commit()
        return await self._collection(collection_id)

    async def _collection(self, collection_id: int) -> FinanceCollection:
        # populate_existing recarrega os itens (selectin) após inserções/remoções
        col = await self.session.get(FinanceCollection, collection_id, populate_existing=True)
        if col is None:
            raise NotFoundError("Cobrança não encontrada")
        return col
