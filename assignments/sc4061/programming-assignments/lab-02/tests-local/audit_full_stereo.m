function audit_full_stereo(materials_dir, run_dir)
% Direct offset accumulation, independent of the submitted convolution code.
for pair = {'corridor', 'triclops'}
    name = pair{1};
    a = load(fullfile(run_dir, ['stereo-', name], [name, '_arrays.mat']));
    assert(isequal(a.L, im2double(im2gray(imread(fullfile(materials_dir, a.results.left_file))))));
    assert(isequal(a.R, im2double(im2gray(imread(fullfile(materials_dir, a.results.right_file))))));
    assert(isequaln(a.D, ssd_disparity(a.L, a.R, 11, 11)));
    [height, width] = size(a.L);
    rows = 6:height-5;
    cols = 6:width-5;
    selected = a.D(rows, cols);
    minima = inf(size(selected));
    selected_cost = inf(size(selected));
    candidates_tested = 0;
    for d = -14:14
        valid = cols-d >= 6 & cols-d <= width-5;
        left_cols = cols(valid);
        costs = zeros(numel(rows), numel(left_cols));
        for dy = -5:5
            for dx = -5:5
                delta = a.L(rows+dy, left_cols+dx)-a.R(rows+dy, left_cols+dx-d);
                costs = costs + delta.^2;
            end
        end
        minima(:, valid) = min(minima(:, valid), costs);
        chosen = selected(:, valid) == d;
        chunk = selected_cost(:, valid);
        chunk(chosen) = costs(chosen);
        selected_cost(:, valid) = chunk;
        candidates_tested = candidates_tested + numel(costs);
    end
    assert(all(isfinite(selected_cost), 'all'));
    max_min_gap = max(abs(selected_cost-minima), [], 'all');
    max_cost_gap = max(abs(selected_cost-a.details.best_ssd(rows, cols)), [], 'all');
    assert(max_min_gap < 1e-12);
    assert(max_cost_gap < 1e-12);
    expected_mask = false(height, width);
    expected_mask(rows, cols) = true;
    assert(isequal(isfinite(a.D), expected_mask));
    fprintf('PASS %s: %d pixels, %d candidate costs; max minimizer gap %.3g, max cost gap %.3g.\n', ...
        name, numel(selected), candidates_tested, max_min_gap, max_cost_gap);
end
end
