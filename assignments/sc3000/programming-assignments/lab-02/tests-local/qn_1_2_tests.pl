:- begin_tests(research_policy).

:- dynamic owns/2, contains_patient_data/1, intern_at/2, uploaded_publicly/2.
:- consult('../work/qn_1_2.pl').

test(sensitive_dataset) :- sensitive(medset).
test(upload_is_publication) :- publishes(anna, medset).
test(no_authorization) :- not_authorized(anna, medset).
test(policy_violation) :- violates_policy(anna).
test(all_violators, true(People == [anna])) :-
    setof(P, violates_policy(P), People).
test(unknown_person, fail) :- violates_policy(unknown_person).

test(rule_generalizes_to_another_person) :-
    setup_call_cleanup(
        (assertz(intern_at(test_intern, visionlab), R1),
         assertz(uploaded_publicly(test_intern, medset), R2)),
        violates_policy(test_intern),
        (erase(R1), erase(R2))
    ).

test(ownership_must_match_intern_group) :-
    setup_call_cleanup(
        (assertz(owns(otherlab, otherdata), R1),
         assertz(contains_patient_data(otherdata), R2),
         assertz(uploaded_publicly(anna, otherdata), R3)),
        (publishes(anna, otherdata), sensitive(otherdata),
         \+ not_authorized(anna, otherdata)),
        (erase(R1), erase(R2), erase(R3))
    ).

test(sensitivity_is_required) :-
    setup_call_cleanup(
        (assertz(owns(visionlab, publicdata), R1),
         assertz(uploaded_publicly(anna, publicdata), R2)),
        \+ not_authorized(anna, publicdata),
        (erase(R1), erase(R2))
    ).

test(publication_is_required) :-
    setup_call_cleanup(
        assertz(intern_at(test_nonpublisher, visionlab), Ref),
        (not_authorized(test_nonpublisher, medset),
         \+ violates_policy(test_nonpublisher)),
        erase(Ref)
    ).

:- end_tests(research_policy).
