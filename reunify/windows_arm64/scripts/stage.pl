#!perl
#
# Stage the Windows ARM64 Release product with the legacy package builder.
#
# This is platforms/windows/packaging/scripts/buildresources.pl with explicit
# directories instead of paths derived from the MSBuild solution layout:
#
#   buildresources.pl                    stage.pl
#   SolutionDir/../..                    --source  (private snapshot)
#   OutDir/../../<Configuration>         --stage
#   <Release>/../VS_Output/temp          --temp    (inside the build tree)
#   VS_Output_ARM64/[CONFIGURATION]      --bin     (CMake output directory)
#
# package_builder.pm, Shipping.pm and the manifests are used unchanged; with
# platform ARM64 the manifests select their <target type="arm64"> sources and
# skip the x64-only payloads (D3DCompiler_43.dll, the win64 GStreamer DLLs).
# The only override maps the binary manifest's VS_Output_ARM64/[CONFIGURATION]
# source folder to the CMake output directory. Unlike buildresources.pl, a packaging failure
# (for example a ZIP that 7z could not create) fails the step.

use strict;
use warnings;
use Getopt::Long;
use File::Spec;
use File::Path;
use Cwd qw(getcwd abs_path);

my ($source_dir, $stage_dir, $temp_dir, $bin_dir, $vc_dir);
my $build_type = 'Release';
my $platform = 'ARM64';
my @path_prepend;
GetOptions(
	'source=s' => \$source_dir,
	'stage=s' => \$stage_dir,
	'temp=s' => \$temp_dir,
	'bin=s' => \$bin_dir,
	'vc-dir=s' => \$vc_dir,
	'configuration=s' => \$build_type,
	'platform=s' => \$platform,
	'path=s' => \@path_prepend,
) or die "bad arguments\n";
for ($source_dir, $stage_dir, $temp_dir, $bin_dir, $vc_dir) {
	die "usage: stage.pl --source DIR --stage DIR --temp DIR --bin DIR --vc-dir DIR [--path DIR]...\n" unless defined $_;
	s{/}{\\}g;
	s{\\+$}{};
}
$vc_dir .= "\\";

# package_builder and Shipping call perl, python, 7z and cl by name. Fail early
# if 7z is not on the packaging process's PATH (the ZIPs would be missing).
my ($perl_dir) = ($^X =~ m{^(.*)[\\/][^\\/]+$});
$ENV{PATH} = join(';', @path_prepend, $perl_dir) . ';' . $ENV{PATH};
$ENV{OPERA_WINDOWS_ARCH} = lc($platform);
my ($seven_zip) = grep { -f $_ } map { File::Spec->catfile($_, '7z.exe') } split /;/, $ENV{PATH};
die "stage.pl: 7z.exe is not on the packaging PATH\n" unless $seven_zip;
print "stage.pl: packaging with $seven_zip\n";

my $windows_dir = File::Spec->catdir($source_dir, 'platforms', 'windows');
unshift @INC,
	File::Spec->catdir($source_dir, 'ubs', 'common'),
	File::Spec->catdir($source_dir, 'ubs', 'common', 'package'),
	File::Spec->catdir($source_dir, 'ubs', 'platforms', 'win-package', 'packaging'),
	File::Spec->catdir($windows_dir, 'packaging', 'scripts');

# MSBuild runs the BuildResources custom step from the project directory.
chdir($windows_dir) or die "chdir $windows_dir: $!\n";

require BrowserJS;
require PublicDomain;
require OperaVersion;
require package_builder;

{
	package reunify_package_builder;
	our @ISA = ('package_builder');
	sub replacePathVariables
	{
		my ($self, $path) = @_;
		$path =~ s{^VS_Output_ARM64/\[CONFIGURATION\]}{$self->{_reunify_bin_rel}};
		return $self->SUPER::replacePathVariables($path);
	}
}

my $packaging_dir = File::Spec->catdir($source_dir, 'ubs', 'platforms', 'win-package');
my $build_nr_file = File::Spec->catfile($source_dir, 'platforms', 'windows', 'windows_ui', 'res', '#BuildNr.rci');
my $lang_list_file = File::Spec->catfile($source_dir, 'adjunct', 'resources', 'lang_list.txt');
my $lang_list_override = File::Spec->catfile($source_dir, 'adjunct', 'resources', 'lang_list_override.txt');
my $region_list_file = File::Spec->catfile($source_dir, 'adjunct', 'resources', 'region_list.txt');

my $build_nr;
open my $bn, '<', $build_nr_file or die "$build_nr_file: $!\n";
while (<$bn>) { if (/^\#define VER_BUILD_NUMBER (\d+)$/) { $build_nr = $1; last; } }
close $bn;
die "VER_BUILD_NUMBER not found in $build_nr_file\n" unless defined $build_nr;

File::Path::mkpath($temp_dir) unless -e $temp_dir;

sub read_list
{
	my ($file) = @_;
	my @items;
	open my $fh, '<', $file or die "$file: $!\n";
	while (<$fh>) { chomp; push @items, $_ unless $_ eq '' or /^#/; }
	close $fh;
	return @items;
}
$lang_list_file = $lang_list_override if -e $lang_list_override;
my @languages = read_list($lang_list_file);
my @regions = read_list($region_list_file);

# buildresources.pl runs the version preprocessing from the compiler directory.
my $cwd = getcwd;
chdir($vc_dir) or die "chdir $vc_dir: $!\n";
my @version = OperaVersion::Get($source_dir, $temp_dir);
chdir($cwd);

$build_type = 'PGO' if $build_type =~ /Instrumented/i;

my $bin_rel = File::Spec->abs2rel($bin_dir, $source_dir);
$bin_rel =~ s{\\}{/}g;

my $pb = reunify_package_builder->new();
$pb->{_reunify_bin_rel} = $bin_rel;
$pb->SetSettings({
	build_nr => $build_nr,
	version => $version[0],
	build_output => $build_type,
	platform => $platform,
	lang_options => '',
	source_dir => $source_dir,
	target_dir => $stage_dir,
	temp_dir => $temp_dir,
	packaging_dir => $packaging_dir,
	sign => 0,
	log_object => undef,
	product => 0,
	languages => \@languages,
	regions => \@regions,
	package_name => undef,
	autoupdate_package_name => undef,
});
my $ok = $pb->Build();
print "stage.pl: version $version[0] build $build_nr, binaries from $bin_rel\n";
die "stage.pl: package_builder reported a failure; see the warnings above\n" unless $ok;
exit 0;
