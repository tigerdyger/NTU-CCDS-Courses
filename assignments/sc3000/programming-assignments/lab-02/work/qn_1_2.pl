owns(visionlab, medset).
contains_patient_data(medset).
intern_at(anna, visionlab).
uploaded_publicly(anna, medset).

sensitive(D) :- contains_patient_data(D).
publishes(P, D) :- uploaded_publicly(P, D).

not_authorized(P, D) :-
    intern_at(P, G),
    owns(G, D),
    sensitive(D).

violates_policy(P) :-
    publishes(P, D),
    sensitive(D),
    not_authorized(P, D).
